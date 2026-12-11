"""Timing Engine (plano.md B.5).

Para cada BUY de smart wallet (smart_wallet_events):
- price_before: fundo local ANTES da compra (sem lookahead)
- prices_after: preco nos horizontes +5m/+30m/+2h/+24h
- forward/excess returns: derivados; excess usa SOL/USD como benchmark
- mfe/mae: max favorable/adverse excursion ate +24h
- timing_lambda: 1.0 = entrou no fundo local, 0.0 = no topo local
- entry_delay_ms: tempo desde o 1o candle do token

REGRA DURA (plano G3): o fundo local usa apenas candles ANTERIORES a compra.
Forward returns usam apenas candles posteriores. Nada de preco interpolado.
"""

from __future__ import annotations

import math
from bisect import bisect_right

from sqlalchemy import select

from ..database import session_scope, write_session
from ..models.token import Token, TokenCandle
from ..models.wallet import SmartWalletEvent, WalletTimingEvent

HORIZONS_MS = {
    "5m": 5 * 60_000,
    "30m": 30 * 60_000,
    "2h": 2 * 3600_000,
    "24h": 24 * 3600_000,
}


def _price_ffill(candles: list[tuple[int, float]], ts: int) -> float | None:
    """Ultimo preco com ts_candle <= ts (forward-fill)."""
    idx = bisect_right([c[0] for c in candles], ts) - 1
    return candles[idx][1] if idx >= 0 else None


def _price_bfill(candles: list[tuple[int, float]], ts: int) -> float | None:
    idx = bisect_right([c[0] for c in candles], ts - 1)
    return candles[idx][1] if idx < len(candles) else None


def compute_timing_for_buy(session, mint: str, buy_ts: int,
                           sol_candles: list[tuple[int, float]] | None = None
                           ) -> dict | None:
    """Calcula timing de uma compra. None se faltar dado de preco."""
    token = session.scalar(select(Token).where(Token.mint == mint))
    if not token:
        return None

    rows = session.execute(
        select(TokenCandle.ts, TokenCandle.close)
        .where(TokenCandle.token_id == token.id)
        .where(TokenCandle.timeframe == "1m")
        .order_by(TokenCandle.ts)
    ).all()
    candles = [(int(ts), float(c)) for ts, c in rows if c]
    if len(candles) < 5:
        return None

    entry = _price_ffill(candles, buy_ts) or _price_bfill(candles, buy_ts)
    if not entry or entry <= 0:
        return None

    pre = [(t, c) for t, c in candles if t < buy_ts]
    post = [(t, c) for t, c in candles if t > buy_ts]

    price_before = min((c for _, c in pre), default=None)
    low_ts = next((t for t, c in reversed(pre) if c == price_before), None) \
        if price_before is not None else None

    prices_after = {}
    forward = {}
    for name, h in HORIZONS_MS.items():
        p = _price_ffill(candles, buy_ts + h)
        prices_after[name] = p
        forward[name] = (p / entry - 1.0) if p else None

    # MFE/MAE ate +24h
    window = [c for t, c in post if t <= buy_ts + HORIZONS_MS["24h"]]
    mfe = (max(window) / entry - 1.0) if window else None
    mae = (min(window) / entry - 1.0) if window else None
    peak_ts = next((t for t, c in post if c == max(window)), None) \
        if window else None
    ttp = int((peak_ts - buy_ts) / 1000) if peak_ts else None

    # Excess vs benchmark SOL (se candles SOL existirem)
    excess = None
    if sol_candles:
        excess = {}
        for name, h in HORIZONS_MS.items():
            if forward[name] is None:
                continue
            s0 = _price_ffill(sol_candles, buy_ts)
            s1 = _price_ffill(sol_candles, buy_ts + h)
            if s0 and s1:
                excess[name] = forward[name] - (s1 / s0 - 1.0)
        excess = excess or None

    entry_delay_ms = buy_ts - candles[0][0]

    lam = None
    if pre and price_before is not None:
        high_before = max(c for _, c in pre)
        if high_before > price_before:
            lam = max(0.0, min(1.0,
                  1.0 - (entry - price_before) / (high_before - price_before)))

    return {
        "price_at_buy": entry, "price_before": price_before,
        "prices_after": prices_after, "forward_returns": forward,
        "mfe": mfe, "mae": mae, "time_to_peak_s": ttp,
        "excess_return_5m": (excess or {}).get("5m"),
        "excess_returns": excess,
        "timing_lambda": lam, "entry_delay_ms": entry_delay_ms,
        "timing_vs_low_ms": (buy_ts - low_ts) if low_ts else None,
    }


def rebuild_timing_events() -> dict:
    """Processa buys de smart_wallet_events -> wallet_timing_events."""
    stats = {"buys": 0, "timed": 0, "skipped": 0}
    with write_session() as session:
        events = session.scalars(
            select(SmartWalletEvent).where(SmartWalletEvent.event_type == "buy")
        ).all()
        done = set(session.scalars(
            select(WalletTimingEvent.event_id)
            .where(WalletTimingEvent.event_id.isnot(None))).all())
        for ev in events:
            if ev.id in done:
                continue
            stats["buys"] += 1
            res = compute_timing_for_buy(session, ev.mint, ev.ts)
            if not res:
                stats["skipped"] += 1
                continue
            stats["timed"] += 1
            session.add(WalletTimingEvent(
                event_id=ev.id, wallet_id=ev.wallet_id, mint=ev.mint,
                buy_ts=ev.ts, signature=ev.signature,
                price_at_buy=res["price_at_buy"],
                price_before=res["price_before"],
                prices_after=res["prices_after"],
                mfe=res["mfe"], mae=res["mae"],
                time_to_peak_s=res["time_to_peak_s"],
                excess_return_5m=res["excess_return_5m"],
                excess_returns=res["excess_returns"],
                timing_lambda=res["timing_lambda"],
                entry_delay_ms=res["entry_delay_ms"],
                timing_vs_low_ms=res["timing_vs_low_ms"],
                computed=True,
            ))
    return stats


def wallet_timing_score(session, wallet_id: int) -> float | None:
    """Score de timing [0,1]: 70% excess return 30m (sigmoide) + 30% lambda.

    None se < 3 observacoes - amostra insuficiente nao gera score.
    """
    rows = session.execute(
        select(WalletTimingEvent.excess_returns, WalletTimingEvent.timing_lambda,
               WalletTimingEvent.prices_after, WalletTimingEvent.price_at_buy)
        .where(WalletTimingEvent.wallet_id == wallet_id)
        .where(WalletTimingEvent.computed == True)  # noqa: E712
    ).all()
    obs = []
    for excess, lam, prices_after, entry in rows:
        e = (excess or {}).get("30m")
        if e is None and entry and prices_after:
            p30 = prices_after.get("30m")
            if p30:
                e = p30 / entry - 1.0  # fallback: forward return sem benchmark
        if e is not None:
            obs.append(0.7 * _sig(e / 0.5) + 0.3 * (lam if lam is not None else 0.5))
        elif lam is not None:
            obs.append(lam)
    if len(obs) < 3:
        return None
    return sum(obs) / len(obs)


def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-x))
