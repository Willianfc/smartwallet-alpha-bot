"""Construcao de candles 1m a partir de dex_swaps.

Preco do swap = quote_amount_sol / |token_amount| (SOL por token).
Candles armazenam preco em USD usando o preco SOL/USD corrente
(o market updater mantem cache; se indisponivel, o candle nao e gerado).

INSERT OR REPLACE: o candle do minuto corrente e reescrito ate fechar.
"""

from __future__ import annotations

import logging
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..database import session_scope, write_session
from ..models.token import DexSwap, Token, TokenCandle

logger = logging.getLogger(__name__)

MIN_MS = 60_000


def build_candles(sol_usd: float | None, since_ms: int, until_ms: int) -> int:
    """Agrega dex_swaps [since, until) em candles 1m. Retorna n upserted."""
    if not sol_usd or sol_usd <= 0:
        return 0
    with session_scope() as session:
        rows = session.execute(
            select(DexSwap.mint, DexSwap.block_time_ms, DexSwap.token_amount,
                   DexSwap.quote_amount_sol, DexSwap.usd_value, DexSwap.side)
            .where(DexSwap.block_time_ms >= since_ms)
            .where(DexSwap.block_time_ms < until_ms)
            .where(DexSwap.token_amount.isnot(None))
            .where(func.abs(DexSwap.quote_amount_sol) >= 0.01)  # sem dust
        ).all()
        mints = {r[0] for r in rows}
        tok_map = dict(session.execute(
            select(Token.mint, Token.id).where(Token.mint.in_(mints))).all()) \
            if mints else {}

    buckets: dict[tuple[int, int], dict] = defaultdict(
        lambda: {"open": None, "high": 0.0, "low": float("inf"),
                 "close": None, "volume_usd": 0.0, "trades": 0,
                 "buys": 0, "sells": 0}
    )
    for mint, ts, token_amt, sol_amt, usd_val, side in rows:
        if not token_amt or not sol_amt:
            continue
        price_usd = abs(sol_amt) / abs(token_amt) * sol_usd
        if price_usd <= 0:
            continue
        token_id = tok_map.get(mint)
        if token_id is None:
            continue
        key = (token_id, ts - ts % MIN_MS)
        b = buckets[key]
        if b["open"] is None:
            b["open"] = price_usd
        b["high"] = max(b["high"], price_usd)
        b["low"] = min(b["low"], price_usd)
        b["close"] = price_usd
        b["volume_usd"] += usd_val if usd_val else abs(sol_amt) * sol_usd
        b["trades"] += 1
        b["buys" if side == "buy" else "sells"] += 1

    n = 0
    with write_session() as session:
        for (token_id, ts), b in buckets.items():
            stmt = sqlite_insert(TokenCandle).values(
                token_id=token_id, timeframe="1m", ts=ts,
                open=b["open"], high=b["high"], low=b["low"], close=b["close"],
                volume_usd=b["volume_usd"], trades=b["trades"],
                buys=b["buys"], sells=b["sells"], source="swaps",
            ).on_conflict_do_update(
                index_elements=["token_id", "timeframe", "ts"],
                set_={"open": b["open"], "high": b["high"], "low": b["low"],
                      "close": b["close"], "volume_usd": b["volume_usd"],
                      "trades": b["trades"], "buys": b["buys"], "sells": b["sells"]},
            )
            session.execute(stmt)
            n += 1
        return n


async def candle_loop(interval_s: int = 60, lookback_min: int = 90) -> None:
    import asyncio
    from ..core.time import now_ms

    while True:
        try:
            now = now_ms()
            # sol_usd vem do market updater via cache compartilhado
            from ..scanner.market import SOL_USD
            n = await asyncio.to_thread(
                build_candles, SOL_USD.price,
                now - lookback_min * MIN_MS, now)
            if n:
                logger.debug("candles upserted: %d", n)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("candle_loop erro")
        await asyncio.sleep(interval_s)
