"""Discovery loop: descobre tokens novos via fontes gratuitas do DexScreener.

Fontes (60 req/min cada, sem key):
- /token-profiles/latest/v1  - tokens novos com perfil
- /token-boosts/latest/v1    - tokens com boost pago recente

Para cada mint novo: token_pairs -> par primario + primeiro snapshot.
Novos lancamentos sem perfil/boost vem da ingestao on-chain (programa
pump.fun curve) - cobertura na iteracao seguinte se necessario.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..core.time import now_ms
from ..database import session_scope, write_session
from ..integrations.dexscreener import (
    DexScreenerClient, normalize_pair, pick_primary_pair,
)
from ..models.token import Token, TokenPair, TokenSnapshot
from ..services import settings_service as svc

logger = logging.getLogger(__name__)

MAX_NEW_PER_CYCLE = 12  # cada mint novo custa 1 chamada token_pairs


def _upsert_token(session, mint: str, symbol=None, name=None,
                  origin=None, chain_created_ms=None) -> int | None:
    now = now_ms()
    stmt = sqlite_insert(Token).values(
        mint=mint, symbol=symbol, name=name, origin=origin,
        chain_created_ms=chain_created_ms, first_seen_ms=now, status="active",
    ).on_conflict_do_nothing(index_elements=["mint"])
    session.execute(stmt)
    return session.scalar(select(Token.id).where(Token.mint == mint))


def _upsert_pair(session, token_id: int, np: dict) -> None:
    now = now_ms()
    stmt = sqlite_insert(TokenPair).values(
        token_id=token_id, dex=np.get("dex") or "unknown",
        pair_address=np["pair_address"], quote_mint=np.get("quote_mint"),
        liquidity_usd=np.get("liquidity_usd"), is_primary=True,
        first_seen_ms=now, last_seen_ms=now,
    ).on_conflict_do_nothing(index_elements=["dex", "pair_address"])
    session.execute(stmt)


def _snapshot(session, token_id: int, np: dict, source: str) -> None:
    session.add(TokenSnapshot(
        token_id=token_id, ts=now_ms(), source=source,
        price_usd=np.get("price_usd"), price_sol=np.get("price_sol"),
        liquidity_usd=np.get("liquidity_usd"), mcap_usd=np.get("mcap_usd"),
        fdv_usd=np.get("fdv_usd"), volume_m5=np.get("volume_m5"),
        volume_h1=np.get("volume_h1"), volume_h6=np.get("volume_h6"),
        volume_h24=np.get("volume_h24"), buys_m5=np.get("buys_m5"),
        sells_m5=np.get("sells_m5"),
        buyers_m5=(np.get("txns") or {}).get("m5", {}).get("buyers"),
        sellers_m5=(np.get("txns") or {}).get("m5", {}).get("sellers"),
        raw=np.get("raw"),
    ))


async def discovery_once(dex: DexScreenerClient) -> dict:
    """Uma rodada de descoberta. Retorna contadores."""
    stats = {"candidates": 0, "new_tokens": 0, "errors": 0}
    candidates: dict[str, dict] = {}

    try:
        for p in await dex.latest_profiles():
            if p.get("tokenAddress"):
                candidates[p["tokenAddress"]] = {"origin": "dexscreener_profile"}
    except Exception as e:
        stats["errors"] += 1
        logger.warning("latest_profiles falhou: %s", e)
    try:
        for p in await dex.latest_boosts():
            if p.get("tokenAddress"):
                candidates.setdefault(p["tokenAddress"], {"origin": "dexscreener_boost"})
    except Exception as e:
        stats["errors"] += 1
        logger.warning("latest_boosts falhou: %s", e)

    stats["candidates"] = len(candidates)
    if not candidates:
        return stats

    with session_scope() as session:
        existing = set(session.scalars(
            select(Token.mint).where(Token.mint.in_(list(candidates)))
        ).all())

    new_mints = [m for m in candidates if m not in existing][:MAX_NEW_PER_CYCLE]
    for mint in new_mints:
        try:
            pairs = await dex.token_pairs(mint)
        except Exception as e:
            stats["errors"] += 1
            logger.debug("token_pairs %s: %s", mint[:8], e)
            pairs = []
        primary = pick_primary_pair(pairs, mint) if pairs else None
        np = normalize_pair(primary) if primary else None

        with write_session() as session:
            token_id = _upsert_token(
                session, mint,
                symbol=(np or {}).get("symbol"), name=(np or {}).get("name"),
                origin=candidates[mint]["origin"],
                chain_created_ms=(np or {}).get("pair_created_ms"),
            )
            if token_id and np and np.get("pair_address"):
                _upsert_pair(session, token_id, np)
                _snapshot(session, token_id, np, "dexscreener")
        stats["new_tokens"] += 1
        logger.info("novo token: %s (%s)", (np or {}).get("symbol") or "?", mint[:12])
    return stats


async def discovery_loop(app, dex: DexScreenerClient) -> None:
    import asyncio
    while True:
        try:
            interval = 60
            with session_scope() as s:
                interval = int(svc.get_value(s, "discovery_interval_s", 60))
            if getattr(app.state, "scanner_paused", False):
                await asyncio.sleep(5)
                continue
            stats = await discovery_once(dex)
            app.state.discovery_stats = stats
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("discovery_loop erro")
            interval = 60
        await asyncio.sleep(max(interval, 15))
