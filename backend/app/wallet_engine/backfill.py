"""Backfill e monitoramento de trades de wallets.

Fonte principal: RPC getSignaturesForAddress(wallet) + getTransaction +
parse_swaps (mesmo parser da ingestao - consistencia garantida).
Helius parsed transactions fica como alternativa quando configurada.
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from sqlalchemy import select

from ..core.time import now_ms
from ..database import session_scope, write_session
from ..ingestion.swap_parser import parse_swaps
from ..integrations.solana_rpc import SolanaRpc
from ..models.token import DexSwap
from ..models.wallet import SmartWalletEvent, Wallet, WalletTrade

logger = logging.getLogger(__name__)


def persist_wallet_swaps(wallet_id: int, swaps: list[dict],
                         detection_lag_ms: int | None = None) -> int:
    """Grava swaps em wallet_trades + smart_wallet_events (buys). Idempotente."""
    n = 0
    with write_session() as session:
        for sw in swaps:
            stmt = sqlite_insert(WalletTrade).values(
                wallet_id=wallet_id, ts=sw["block_time_ms"],
                signature=sw["signature"], ix_index=sw["ix_index"],
                mint=sw["mint"], side=sw["side"],
                token_amount=sw["token_amount"], sol_amount=sw["quote_amount_sol"],
                usd_value=sw.get("usd_value"), fee_lamports=sw.get("fee_lamports"),
                source="rpc",
            ).on_conflict_do_nothing(
                index_elements=["wallet_id", "signature", "ix_index"])
            result = session.execute(stmt)
            if (result.rowcount or 0) > 0:
                n += 1
                if sw["side"] == "buy":
                    session.add(SmartWalletEvent(
                        wallet_id=wallet_id, mint=sw["mint"],
                        ts=sw["block_time_ms"], event_type="buy",
                        signature=sw["signature"],
                        token_amount=sw["token_amount"],
                        detection_lag_ms=detection_lag_ms,
                    ))
    return n


def _known_sigs(wallet_id: int, sigs: list[str]) -> set[str]:
    """Assinaturas desta wallet ja persistidas - nao pagar getTransaction
    de novo para o que ja esta no banco (dedup antes do RPC, nao depois)."""
    if not sigs:
        return set()
    with session_scope() as session:
        rows = session.execute(
            select(WalletTrade.signature)
            .where(WalletTrade.wallet_id == wallet_id)
            .where(WalletTrade.signature.in_(sigs))
        ).scalars().all()
        return set(rows)


def import_from_dex_swaps(wallet_id: int, lookback_ms: int = 30 * 86_400_000) -> int:
    """Importa para wallet_trades os swaps JA ingeridos pelo pipeline de pares.

    Fonte de dados real e gratuita: nenhuma chamada RPC. O backfill RPC
    complementa com o historico que nao passou pelos pares monitorados.
    """
    with session_scope() as session:
        wallet = session.get(Wallet, wallet_id)
        if not wallet:
            return 0
        rows = session.execute(
            select(DexSwap).where(DexSwap.wallet == wallet.address)
            .where(DexSwap.block_time_ms >= now_ms() - lookback_ms)
        ).scalars().all()
        swaps = [{
            "signature": r.signature, "ix_index": r.ix_index,
            "block_time_ms": r.block_time_ms, "mint": r.mint, "side": r.side,
            "token_amount": r.token_amount, "quote_amount_sol": r.quote_amount_sol,
            "usd_value": r.usd_value, "fee_lamports": None,
        } for r in rows if r.side and r.mint]
    return persist_wallet_swaps(wallet_id, swaps)


async def backfill_wallet(rpc: SolanaRpc, wallet_id: int,
                          max_signatures: int = 200) -> dict:
    """Puxa historico de uma wallet (paginado) e grava trades."""
    stats = {"sigs": 0, "swaps": 0, "errors": 0}
    with session_scope() as session:
        wallet = session.get(Wallet, wallet_id)
    if not wallet:
        return stats

    # Caminho Helius: getTransactionsForAddress traz a pagina inteira ja
    # completa (~10 creditos/100 txs) - muito mais barato que sig+getTransaction
    if rpc.helius_available():
        return await _backfill_via_gta(rpc, wallet, max_signatures, stats)

    before = None
    fetched = 0
    while fetched < max_signatures:
        try:
            sigs = await rpc.get_signatures_for_address(
                wallet.address, limit=100, before=before)
        except Exception as e:
            stats["errors"] += 1
            logger.warning("sigs %s: %s", wallet.address[:8], e)
            break
        if not sigs:
            break
        known = await asyncio.to_thread(
            _known_sigs, wallet_id,
            [s["signature"] for s in sigs if s.get("signature")])
        new_in_page = False
        for s in sigs:
            sig = s.get("signature")
            if not sig or s.get("err"):
                continue
            fetched += 1
            stats["sigs"] += 1
            if sig in known:
                continue
            new_in_page = True
            try:
                tx = await rpc.get_transaction(sig)
            except Exception:
                stats["errors"] += 1
                continue
            if not tx:
                continue
            swaps = [sw for sw in parse_swaps(tx, signature=sig)
                     if sw["wallet"] == wallet.address]
            stats["swaps"] += await asyncio.to_thread(
                persist_wallet_swaps, wallet_id, swaps)
            if fetched >= max_signatures:
                break
        if not new_in_page:
            break  # pagina inteira ja conhecida: historico coberto
        before = sigs[-1].get("signature")
        if len(sigs) < 100:
            break
    return stats


async def _backfill_via_gta(rpc: SolanaRpc, wallet: Wallet,
                            max_signatures: int, stats: dict) -> dict:
    """Backfill via getTransactionsForAddress (Helius): paginas de ate 100
    txs completas por chamada. Para quando a pagina ja e toda conhecida."""
    pt: str | None = None
    fetched = 0
    while fetched < max_signatures:
        try:
            r = await rpc.get_transactions_for_address(
                wallet.address,
                limit=min(100, max(10, max_signatures - fetched)),
                pagination_token=pt, token_accounts=True)
        except Exception as e:
            stats["errors"] += 1
            logger.warning("gTFA %s: %s", wallet.address[:8], e)
            break
        data = r.get("data") or []
        if not data:
            break
        sigs = [t.get("signature") for t in data if t.get("signature")]
        known = await asyncio.to_thread(_known_sigs, wallet.id, sigs)
        new_in_page = False
        for tx in data:
            sig = tx.get("signature")
            if not sig:
                continue
            fetched += 1
            stats["sigs"] += 1
            if sig in known:
                continue
            new_in_page = True
            swaps = [sw for sw in parse_swaps(tx, signature=sig)
                     if sw["wallet"] == wallet.address]
            stats["swaps"] += await asyncio.to_thread(
                persist_wallet_swaps, wallet.id, swaps)
            if fetched >= max_signatures:
                break
        pt = r.get("paginationToken")
        if not new_in_page or not pt:
            break
    return stats


async def poll_wallet(rpc: SolanaRpc, wallet_id: int, limit: int = 20) -> int:
    """Rodada de monitoramento: so as ultimas assinaturas."""
    with session_scope() as session:
        wallet = session.get(Wallet, wallet_id)
    if not wallet:
        return 0
    try:
        sigs = await rpc.get_signatures_for_address(wallet.address, limit=limit)
    except Exception:
        return 0
    known = await asyncio.to_thread(
        _known_sigs, wallet_id,
        [s["signature"] for s in sigs if s.get("signature")])
    n = 0
    for s in sigs:
        sig = s.get("signature")
        if not sig or s.get("err") or sig in known:
            continue
        try:
            tx = await rpc.get_transaction(sig)
        except Exception:
            continue
        if not tx:
            continue
        lag = now_ms() - (tx.get("blockTime") or 0) * 1000
        swaps = [sw for sw in parse_swaps(tx, signature=sig)
                 if sw["wallet"] == wallet.address]
        n += await asyncio.to_thread(
            persist_wallet_swaps, wallet_id, swaps,
            max(lag, 0))
    return n
