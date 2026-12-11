"""Features de token para o Coin Score.

Fontes (todas reais, as_of=agora):
- TokenSnapshot mais recente (preco, liquidez, mcap, volume, buys/sells)
- TokenCandle 1m (momentum, volatilidade via desvio de retornos)
- DexSwap agregado (compradores/vendedores unicos, concentracao)
- Token (idade on-chain)

REGRA: so usa dados com ts <= agora. Nada de forward data.
Feature que nao da para calcular -> None (explicito no payload).
"""

from __future__ import annotations

from bisect import bisect_right
from math import sqrt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.time import now_ms
from ..models.token import DexSwap, Token, TokenSnapshot

FEATURE_VERSION = "coin_v2"
HORIZON_TOL_MS = 5 * 60_000


def latest_snapshot(session: Session, token_id: int) -> TokenSnapshot | None:
    return session.scalar(
        select(TokenSnapshot).where(TokenSnapshot.token_id == token_id)
        .order_by(TokenSnapshot.ts.desc()).limit(1))


def price_series(session: Session, token_id: int, since_ms: int,
                 until_ms: int) -> list[tuple[int, float]]:
    """Serie de precos (ts, price_usd) dos snapshots - fonte unica de preco.

    Candles de swaps tinham precos corrompidos (dust/multi-hop, erro de
    ate 1e4x); snapshots do DexScreener sao a mesma fonte da entrada.
    """
    rows = session.execute(
        select(TokenSnapshot.ts, TokenSnapshot.price_usd)
        .where(TokenSnapshot.token_id == token_id)
        .where(TokenSnapshot.ts >= since_ms)
        .where(TokenSnapshot.ts <= until_ms)
        .where(TokenSnapshot.price_usd.isnot(None))
        .order_by(TokenSnapshot.ts)).all()
    return [(int(t), float(p)) for t, p in rows if p and p > 0]


def minute_closes(series: list[tuple[int, float]]) -> list[tuple[int, float]]:
    """Ultimo preco de cada minuto (resample 1m)."""
    out: dict[int, float] = {}
    for t, p in series:
        out[t - t % 60_000] = p
    return sorted(out.items())


def _returns(series: list[tuple[int, float]], horizon_ms: int,
             now: int) -> float | None:
    """Retorno do ultimo preco vs preco de ~horizon atras (tolerancia 5min)."""
    if len(series) < 2:
        return None
    p1 = series[-1][1]
    target = now - horizon_ms
    idx = bisect_right([c[0] for c in series], target) - 1
    if idx < 0 or target - series[idx][0] > HORIZON_TOL_MS:
        return None
    p0 = series[idx][1]
    return p1 / p0 - 1.0 if p0 else None


def volatility(series: list[tuple[int, float]], window_ms: int,
               now: int) -> float | None:
    """Desvio-padrao dos retornos 1m na janela (em frac)."""
    mc = [(t, p) for t, p in minute_closes(series) if t >= now - window_ms]
    rets = [mc[i][1] / mc[i - 1][1] - 1 for i in range(1, len(mc))]
    if len(rets) < 5:
        return None
    m = sum(rets) / len(rets)
    return sqrt(sum((r - m) ** 2 for r in rets) / (len(rets) - 1))


def atr_pct(series: list[tuple[int, float]], now: int,
            n: int = 14) -> float | None:
    """Media do |retorno 1m| dos ultimos n minutos (proxy de ATR%)."""
    mc = [p for t, p in minute_closes(series) if t >= now - (n + 1) * 60_000]
    rets = [abs(mc[i] / mc[i - 1] - 1) for i in range(1, len(mc))]
    return sum(rets) / len(rets) if len(rets) >= 5 else None


def compute_features(session: Session, mint: str) -> dict | None:
    """Vetor de features as_of=now. None se token desconhecido."""
    tok = session.scalar(select(Token).where(Token.mint == mint))
    if not tok:
        return None
    now = now_ms()

    snap = latest_snapshot(session, tok.id)
    cd = price_series(session, tok.id, now - 65 * 60_000, now)

    swap_stats = session.execute(
        select(func.count(), func.count(func.distinct(DexSwap.wallet)))
        .where(DexSwap.mint == mint)
        .where(DexSwap.side == "buy")
        .where(DexSwap.block_time_ms >= now - 3600_000)
    ).one()
    buyers_h1 = swap_stats[1] or 0

    age_h = (now - tok.chain_created_ms) / 3600_000 if tok.chain_created_ms \
        else (now - tok.first_seen_ms) / 3600_000

    buys_m5 = (snap.buys_m5 if snap else None) or 0
    sells_m5 = (snap.sells_m5 if snap else None) or 0

    return {
        "feature_version": FEATURE_VERSION, "mint": mint, "as_of_ms": now,
        "token_id": tok.id,
        # snapshot
        "price_usd": snap.price_usd if snap else None,
        "liquidity_usd": snap.liquidity_usd if snap else None,
        "mcap_usd": snap.mcap_usd if snap else None,
        "fdv_usd": snap.fdv_usd if snap else None,
        "volume_m5": snap.volume_m5 if snap else None,
        "volume_h1": snap.volume_h1 if snap else None,
        "volume_h24": snap.volume_h24 if snap else None,
        "buys_m5": buys_m5, "sells_m5": sells_m5,
        "buy_sell_ratio_m5": (buys_m5 / sells_m5) if sells_m5 else
                             (float(buys_m5) if buys_m5 else None),
        "snapshot_age_ms": (now - snap.ts) if snap else None,
        # cadeia on-chain
        "age_hours": age_h,
        "buyers_h1": buyers_h1,
        # derivados da serie de snapshots (fonte unica de preco)
        "ret_5m": _returns(cd, 5 * 60_000, now),
        "ret_30m": _returns(cd, 30 * 60_000, now),
        "ret_1h": _returns(cd, 3600_000, now),
        "vol_15m": volatility(cd, 15 * 60_000, now),
        "n_snapshots_1h": len(cd),
    }
