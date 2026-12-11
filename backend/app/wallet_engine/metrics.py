"""Metricas estatisticas de wallets (plano.md B.4).

Bayesiano e conservador:
- Win rate: Beta-Binomial com prior empirico -> usa quantil 10% (LCB)
- Expectancy: media winsorizada + shrinkage normal-normal -> LCB
- Profit factor, MDD da curva de equity, consistencia semanal
- Metricas incalculaveis -> None (nunca inventadas)
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from scipy import stats as st

Z_LCB = st.norm.ppf(0.10)  # quantil 10% unilateral


@dataclass
class WalletMetrics:
    n_cycles: int
    n_wins: int
    n_known: int                     # ciclos com basis conhecido
    realized_pnl_sol: float
    roi: float | None                # pnl / spent
    win_rate_lcb: float | None       # quantil 10% do posterior
    expectancy_lcb_sol: float | None # media encolhida - 1.28*se
    profit_factor: float | None      # wins / |losses|
    avg_win_sol: float | None
    avg_loss_sol: float | None
    max_drawdown_pct: float | None
    consistency_weeks: float | None  # frac semanas positivas
    avg_holding_s: float | None
    top1_share: float | None         # concentracao do maior win
    trades_per_day: float | None


def winsorize(x: np.ndarray, lo=0.05, hi=0.95) -> np.ndarray:
    if len(x) < 4:
        return x
    q = np.quantile(x, [lo, hi])
    return np.clip(x, q[0], q[1])


def beta_prior_population(win_rates: np.ndarray, ns: np.ndarray) -> tuple[float, float]:
    """Empirical Bayes: ajusta prior Beta(alpha,beta) na populacao por
    metodo dos momentos. Fallback conservador Beta(1,1)."""
    mask = ns >= 5
    if mask.sum() < 5:
        return 1.0, 1.0
    p = win_rates[mask]
    m, v = p.mean(), p.var(ddof=1)
    if v <= 0 or m <= 0 or m >= 1:
        return 1.0, 1.0
    common = m * (1 - m) / v - 1
    if common <= 0:
        return 1.0, 1.0
    return max(m * common, 0.5), max((1 - m) * common, 0.5)


def compute_metrics(cycles: list, period_start_ms: int | None = None) -> WalletMetrics:
    """cycles: lista de CycleResult/obj com campos closed, realized_pnl_sol,
    spent_sol, proceeds_sol, cost_basis_known, holding_ms, closed_ms."""
    cs = [c for c in cycles if c.closed and c.cost_basis_known
          and c.realized_pnl_sol is not None]
    if period_start_ms:
        cs = [c for c in cs if (c.closed_ms or 0) >= period_start_ms]

    n = len(cs)
    pnl = np.array([c.realized_pnl_sol for c in cs], dtype=float)
    wins = pnl[pnl > 0]
    losses = pnl[pnl <= 0]
    spent = sum(c.spent_sol or 0 for c in cs)
    proceeds = sum(c.proceeds_sol or 0 for c in cs)
    total_pnl = float(pnl.sum()) if n else 0.0

    # Win rate LCB (Beta posterior vs prior uninformado aqui; a populacao
    # ajusta o prior no score.py)
    a_post, b_post = 1.0 + len(wins), 1.0 + len(losses)
    win_rate_lcb = float(st.beta.ppf(0.10, a_post, b_post)) if n else None

    # Expectancy: media winsorizada; LCB = xbar - z*se (conservador)
    exp_lcb = None
    if n >= 3:
        w = winsorize(pnl)
        se = w.std(ddof=1) / math.sqrt(n)
        exp_lcb = float(w.mean() + Z_LCB * se)  # Z_LCB negativo

    pf = float(wins.sum() / abs(losses.sum())) if len(losses) and losses.sum() != 0 else (
        float("inf") if len(wins) and n else None)

    # MDD da equity curve (ordem de fechamento)
    equity = np.cumsum(pnl) if n else np.array([])
    peak = np.maximum.accumulate(np.concatenate([[0], equity])) if n else np.array([0])
    dd = (peak - np.concatenate([[0], equity])) if n else np.array([0])
    max_dd = float(dd.max())
    peak_val = float(peak.max()) or 1.0
    mdd_pct = max_dd / max(peak_val, abs(total_pnl), 1e-9) if n else None

    # Consistencia semanal
    week = {}
    for c in cs:
        k = (c.closed_ms or 0) // (7 * 86_400_000)
        week[k] = week.get(k, 0.0) + c.realized_pnl_sol
    cons = None
    if len(week) >= 3:
        cons = sum(1 for v in week.values() if v > 0) / len(week)

    holdings = [c.holding_ms for c in cs if c.holding_ms]
    top1 = float(wins.max() / wins.sum()) if len(wins) and wins.sum() > 0 else None

    return WalletMetrics(
        n_cycles=n, n_wins=len(wins), n_known=n,
        realized_pnl_sol=total_pnl,
        roi=total_pnl / spent if spent > 0 else None,
        win_rate_lcb=win_rate_lcb,
        expectancy_lcb_sol=exp_lcb,
        profit_factor=pf,
        avg_win_sol=float(wins.mean()) if len(wins) else None,
        avg_loss_sol=float(losses.mean()) if len(losses) else None,
        max_drawdown_pct=mdd_pct,
        consistency_weeks=cons,
        avg_holding_s=(sum(holdings) / len(holdings) / 1000) if holdings else None,
        top1_share=top1,
        trades_per_day=None,  # preenchido pelo caller com span temporal
    )
