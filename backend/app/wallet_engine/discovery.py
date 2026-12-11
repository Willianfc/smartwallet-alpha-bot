"""Descoberta de wallets candidatas a 'smart' a partir dos proprios dex_swaps.

Heuristica (sem depender de leaderboards externos):
- Wallets que compraram cedo tokens que depois subiram >= X% dentro de 30min.
- Com >= MIN_BUY_WINNERS compras vencedoras -> candidata a 'observed'.

Viés de selecao controlado depois: o Trader Score so ganha poder preditivo
se a performance persistir out-of-sample (teste de persistencia, plano G5).
"""

from __future__ import annotations

import logging
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..core.time import now_ms
from ..database import session_scope, write_session
from ..models.token import DexSwap
from ..models.wallet import Wallet

logger = logging.getLogger(__name__)

WIN_RETURN = 1.0          # +100% = vencedor
WIN_HORIZON_MS = 30 * 60_000
MIN_WINNING_BUYS = 2      # minimo de compras vencedoras para candidatar
MIN_BUY_SOL = 0.01        # descarta dust (delta de SOL ~ so taxa)
ENTRY_TOL_MS = 5 * 60_000


def discover_from_swaps(lookback_ms: int = 7 * 24 * 3600 * 1000) -> dict:
    """Rankeia compradores cedo de tokens que explodiram."""
    since = now_ms() - lookback_ms
    stats = {"buys_scanned": 0, "candidates": 0, "new_wallets": 0}

    from bisect import bisect_left

    from ..coin_engine.features import price_series
    from ..models.token import Token

    with session_scope() as session:  # so leitura: sem segurar o lock de escrita
        buys = session.execute(
            select(DexSwap.wallet, DexSwap.mint, DexSwap.block_time_ms)
            .where(DexSwap.side == "buy")
            .where(DexSwap.block_time_ms >= since)
            .where(DexSwap.wallet.isnot(None))
            .where(func.abs(DexSwap.quote_amount_sol) >= MIN_BUY_SOL)
        ).all()
        stats["buys_scanned"] = len(buys)

        # Vencedor = preco de SNAPSHOT (fonte unica, nao o preco do swap,
        # que tinha outliers de dust/multi-hop gerando "winners" falsos):
        # snapshot ~no momento da compra vs maximo nos 30min seguintes.
        by_mint: dict[str, list[tuple[str, int]]] = defaultdict(list)
        for wallet, mint, ts in buys:
            by_mint[mint].append((wallet, ts))
        tok_ids = dict(session.execute(
            select(Token.mint, Token.id)
            .where(Token.mint.in_(list(by_mint)))).all()) if by_mint else {}

        winning_wallets: dict[str, int] = defaultdict(int)
        for mint, mbuys in by_mint.items():
            tid = tok_ids.get(mint)
            if not tid:
                continue
            series = price_series(session, tid, since,
                                  now_ms())
            if len(series) < 3:
                continue
            tss = [t for t, _ in series]
            for wallet, ts in mbuys:
                i = bisect_left(tss, ts)
                if i >= len(series) or series[i][0] - ts > ENTRY_TOL_MS:
                    continue
                buy_price = series[i][1]
                fwd = [p for t2, p in series[i + 1:]
                       if t2 <= ts + WIN_HORIZON_MS]
                if fwd and max(fwd) >= buy_price * (1 + WIN_RETURN):
                    winning_wallets[wallet] += 1

        candidates = {w for w, n in winning_wallets.items() if n >= MIN_WINNING_BUYS}
        stats["candidates"] = len(candidates)

        existing = set(session.scalars(
            select(Wallet.address).where(Wallet.address.in_(candidates))
        ).all()) if candidates else set()

    with write_session() as session:
        for w in candidates - existing:
            stmt = sqlite_insert(Wallet).values(
                address=w, source="scanner", status="observed",
                first_seen_ms=now_ms(),
            ).on_conflict_do_nothing(index_elements=["address"])
            session.execute(stmt)
            stats["new_wallets"] += 1

    return stats
