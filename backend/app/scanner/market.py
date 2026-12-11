"""Market updater: snapshots em lote dos tokens prioritarios.

- tokens_batch: ate 30 mints por chamada -> snapshots + atualiza liquidez dos pares
- Tambem atualiza SOL_USD (par WSOL/USDC) - usado pelo candle builder e
  pela contabilidade em USD.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

from sqlalchemy import select

from ..core.time import now_ms
from ..database import session_scope, write_session
from ..integrations.dexscreener import (
    DexScreenerClient, normalize_pair, pick_primary_pair,
)
from ..ingestion.programs import USDC_MINT, WSOL_MINT
from ..models.token import Token, TokenPair, TokenSnapshot
from ..services import settings_service as svc
from .priority import compute_queue

logger = logging.getLogger(__name__)


@dataclass
class _SolUsd:
    price: float | None = None
    updated_ms: int = 0


SOL_USD = _SolUsd()


async def update_sol_usd(dex: DexScreenerClient) -> None:
    """Preco SOL/USD via DexScreener (par WSOL/USDC mais liquido)."""
    pairs = await dex.tokens_batch([WSOL_MINT])
    usdc_pairs = [p for p in pairs
                  if (p.get("quoteToken") or {}).get("address") == USDC_MINT]
    best = pick_primary_pair(usdc_pairs or pairs, WSOL_MINT)
    if best and best.get("priceUsd"):
        SOL_USD.price = float(best["priceUsd"])
        SOL_USD.updated_ms = now_ms()


async def market_update_once(dex: DexScreenerClient, max_tokens: int = 90) -> dict:
    stats = {"queued": 0, "snapshots": 0, "sol_usd": SOL_USD.price, "errors": 0}
    def _queue() -> list[dict]:
        with session_scope() as session:
            return compute_queue(session, limit=max_tokens)

    queue = await asyncio.to_thread(_queue)
    stats["queued"] = len(queue)
    mints = [q["mint"] for q in queue]
    id_by_mint = {q["mint"]: q["token_id"] for q in queue}
    if not mints:
        return stats

    try:
        pairs = await dex.tokens_batch(mints)
    except Exception as e:
        stats["errors"] += 1
        logger.warning("tokens_batch falhou: %s", e)
        return stats

    by_mint: dict[str, list[dict]] = {}
    for p in pairs:
        m = (p.get("baseToken") or {}).get("address")
        if m:
            by_mint.setdefault(m, []).append(p)

    with write_session() as session:
        now = now_ms()
        for mint, plist in by_mint.items():
            token_id = id_by_mint.get(mint)
            if not token_id:
                continue
            primary = pick_primary_pair(plist, mint)
            if not primary:
                continue
            np = normalize_pair(primary)
            session.add(TokenSnapshot(
                token_id=token_id, ts=now, source="dexscreener",
                price_usd=np["price_usd"], price_sol=np["price_sol"],
                liquidity_usd=np["liquidity_usd"], mcap_usd=np["mcap_usd"],
                fdv_usd=np["fdv_usd"], volume_m5=np["volume_m5"],
                volume_h1=np["volume_h1"], volume_h6=np["volume_h6"],
                volume_h24=np["volume_h24"], buys_m5=np["buys_m5"],
                sells_m5=np["sells_m5"], raw=None,
            ))
            # Atualiza par primario (liquidez/quote) e cria pares novos
            for p in plist:
                np2 = normalize_pair(p)
                if not np2.get("pair_address"):
                    continue
                existing = session.scalar(
                    select(TokenPair).where(
                        TokenPair.dex == (np2.get("dex") or "unknown"),
                        TokenPair.pair_address == np2["pair_address"],
                    )
                )
                if existing:
                    existing.liquidity_usd = np2.get("liquidity_usd")
                    existing.last_seen_ms = now
                    existing.is_primary = (p is primary)
                else:
                    session.add(TokenPair(
                        token_id=token_id, dex=np2.get("dex") or "unknown",
                        pair_address=np2["pair_address"], quote_mint=np2.get("quote_mint"),
                        liquidity_usd=np2.get("liquidity_usd"),
                        is_primary=(p is primary),
                        first_seen_ms=now, last_seen_ms=now,
                    ))
            # metadados do token
            tok = session.get(Token, token_id)
            if tok and not tok.symbol and np.get("symbol"):
                tok.symbol = np["symbol"]
                tok.name = np.get("name")
            stats["snapshots"] += 1
    return stats


async def market_loop(app, dex: DexScreenerClient) -> None:
    sol_counter = 0
    while True:
        try:
            interval = 20
            with session_scope() as s:
                interval = int(svc.get_value(s, "market_update_interval_s", 60))
            if getattr(app.state, "scanner_paused", False):
                await asyncio.sleep(5)
                continue
            sol_counter += 1
            if sol_counter % 15 == 1:  # SOL/USD a cada ~5min
                try:
                    await update_sol_usd(dex)
                except Exception as e:
                    logger.debug("sol_usd: %s", e)
            stats = await market_update_once(dex)
            app.state.market_stats = stats
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("market_loop erro")
            interval = 30
        await asyncio.sleep(max(interval, 10))
