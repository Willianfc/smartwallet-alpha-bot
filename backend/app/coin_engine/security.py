"""Checagens de seguranca on-chain do mint (SPL Token / Token-2022).

Via getAccountInfo(jsonParsed) do mint:
- mintAuthority presente  -> warn (supply pode inflar)
- freezeAuthority presente -> VETO (dev pode congelar a sua posicao)
- Token-2022 transferFeeConfig > 0 -> VETO (taxa oculta na saida)
- Token-2022 permanentDelegate -> VETO
- Token-2022 transferHook / nonTransferable -> VETO
- defaultAccountState frozen -> VETO

Resultado persistido em token_security_checks (cache de 24h - mint
authorities raramente mudam, mas revogacoes acontecem: checar de novo).
Sem dados -> passed=None (desconhecido), NUNCA assumido seguro.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.time import now_ms
from ..models.token import Token, TokenSecurityCheck

logger = logging.getLogger(__name__)

CACHE_MS = 24 * 3600_000
VETO_EXTENSIONS = {"permanentDelegate", "transferHook", "nonTransferable",
                   "defaultAccountState"}


async def fetch_checks(rpc, mint: str) -> list[dict]:
    """Busca on-chain e avalia um mint. SEM sessao - seguro awaitar.

    Separado de persist_checks() para que nenhum write_session() (lock de
    escrita global) atravesse um await - lock de thread em cima de await
    deadlocka o event loop inteiro.
    """
    results: list[dict] = []

    def add(name: str, passed: bool | None, severity: str, details: dict):
        results.append({"check": name, "passed": passed,
                        "severity": severity, "details": details})

    try:
        info = await rpc.get_account_info(mint)
    except Exception as e:
        add("rpc_account_info", None, "info", {"error": str(e)[:200]})
        return results

    if not info:
        add("mint_account_exists", False, "veto", {"reason": "conta inexistente"})
        return results

    data = info.get("data") or {}
    parsed = data.get("parsed") or {}
    inf = parsed.get("info") or {}
    if parsed.get("type") != "mint":
        add("is_mint", False, "veto", {"type": parsed.get("type")})
        return results
    add("is_mint", True, "info", {})

    program = info.get("owner") or ""
    is_2022 = "TokenzQd" in program or "2022" in program
    add("program", True, "info", {"program": program, "token_2022": is_2022})

    mint_auth = inf.get("mintAuthority")
    add("mint_authority_revoked", mint_auth is None,
        "info" if mint_auth is None else "warn",
        {"mintAuthority": mint_auth})

    freeze_auth = inf.get("freezeAuthority")
    add("freeze_authority_revoked", freeze_auth is None,
        "info" if freeze_auth is None else "veto",
        {"freezeAuthority": freeze_auth})

    # Extensoes Token-2022
    for ext in parsed.get("extensions") or []:
        name = ext.get("extension") or ""
        if name == "transferFeeConfig":
            fee = (((ext.get("state") or {}).get("newerTransferFee") or {})
                   .get("transferFeeBasisPoints") or 0)
            add("transfer_fee_zero", int(fee) == 0,
                "info" if int(fee) == 0 else "veto", {"bps": fee})
        elif name in VETO_EXTENSIONS:
            add(f"extension_{name}", False, "veto", {"state": ext.get("state")})

    return results


def persist_checks(session: Session, token_id: int,
                   results: list[dict]) -> None:
    """Grava resultados de fetch_checks (tx curta, sem await dentro)."""
    now = now_ms()
    for r in results:
        session.add(TokenSecurityCheck(
            token_id=token_id, ts=now, source="internal",
            check_name=r["check"], passed=r["passed"],
            severity=r["severity"], details=r["details"]))


async def run_checks(rpc, session: Session, token_id: int) -> list[dict]:
    """Fetch + persist numa unica chamada (uso fora de write_session)."""
    tok = session.get(Token, token_id)
    if not tok:
        return []
    results = await fetch_checks(rpc, tok.mint)
    persist_checks(session, token_id, results)
    return results


def checks_fresh(session: Session, token_id: int) -> bool:
    """Ha checks recentes (<24h) para este token?"""
    last = session.scalar(
        select(TokenSecurityCheck.ts)
        .where(TokenSecurityCheck.token_id == token_id)
        .order_by(TokenSecurityCheck.ts.desc()).limit(1))
    return bool(last and now_ms() - last < CACHE_MS)


def vetoed(session: Session, token_id: int) -> list[str]:
    """Nomes dos checks com veto reprovado na rodada mais recente."""
    last = session.scalar(
        select(TokenSecurityCheck.ts)
        .where(TokenSecurityCheck.token_id == token_id)
        .order_by(TokenSecurityCheck.ts.desc()).limit(1))
    if not last:
        return []
    rows = session.execute(
        select(TokenSecurityCheck.check_name)
        .where(TokenSecurityCheck.token_id == token_id)
        .where(TokenSecurityCheck.ts == last)
        .where(TokenSecurityCheck.severity == "veto")
        .where(TokenSecurityCheck.passed == False)  # noqa: E712
    ).all()
    return [r[0] for r in rows]
