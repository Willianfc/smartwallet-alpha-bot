"""Trader Score (0-100) e rankings.

Score = 100 * CDF(percentil) de combinacao de LCBs (conservador por desenho):
- expectancy_lcb (40%)
- win_rate_lcb   (20%)
- consistency    (15%)
- profit_factor  (15%, cap em 5)
- drawdown       (10%, penalidade)
- timing_score   (bonus quando existir, ate +10)

Regras duras:
- < MIN_CYCLES ciclos fechados -> nao ranqueia ('observacao')
- top1_share > 0.5 -> penalidade x0.5 (um unico trade nao define o score)
- is_bot -> excluido

Persistencia de skill (plano G5): verificada separadamente via
correlacao de Spearman rank entre janelas consecutivas.
"""

from __future__ import annotations

import logging
import math

import numpy as np
from scipy import stats as st
from sqlalchemy import select

from ..core.time import now_ms
from ..database import session_scope, write_session
from ..models.wallet import (
    Wallet, WalletPosition, WalletRanking, WalletSnapshot,
)
from .positions import CycleResult
from .metrics import WalletMetrics

logger = logging.getLogger(__name__)

MIN_CYCLES = 20       # minimo para entrar no ranking
MIN_CYCLES_SCORED = 5 # abaixo disso nem score parcial

W_EXP, W_WR, W_CONS, W_PF, W_DD = 0.40, 0.20, 0.15, 0.15, 0.10
TIMING_BONUS_MAX = 10.0


def trader_score(m: WalletMetrics, timing_score: float | None = None) -> float | None:
    """Score 0-100. None se amostra insuficiente."""
    if m.n_cycles < MIN_CYCLES_SCORED or m.expectancy_lcb_sol is None:
        return None

    # Normalizacoes com squash logistico (caudas pesadas de PnL)
    exp_s = 1 / (1 + math.exp(-m.expectancy_lcb_sol / 0.5))       # SOL
    wr_s = m.win_rate_lcb or 0.0
    cons_s = m.consistency_weeks or 0.5
    pf_s = min((m.profit_factor or 0.0), 5.0) / 5.0
    dd_s = 1.0 - min(m.max_drawdown_pct or 0.0, 1.0)

    base = (W_EXP * exp_s + W_WR * wr_s + W_CONS * cons_s
            + W_PF * pf_s + W_DD * dd_s)
    score = 100.0 * base

    # Penalidade de concentracao: um trade enorme nao carrega o score
    if m.top1_share and m.top1_share > 0.5:
        score *= 0.5

    # Penalidade de amostra pequena (5-19 ciclos): escala parcial
    if m.n_cycles < MIN_CYCLES:
        score *= m.n_cycles / MIN_CYCLES

    if timing_score is not None:
        score += TIMING_BONUS_MAX * min(max(timing_score, 0), 1)

    return round(min(max(score, 0.0), 100.0), 2)


def score_to_percentile(scores: list[float]) -> dict[float, float]:
    """Percentil de cada score na coorte (0-100)."""
    if not scores:
        return {}
    arr = np.array(scores, dtype=float)
    return {s: float((arr <= s).mean() * 100) for s in scores}


def update_rankings(scope: str = "overall", scope_key: str | None = None,
                    min_cycles: int = MIN_CYCLES_SCORED) -> dict:
    """Recalcula ranking para um escopo. Persiste snapshots + rankings."""
    from .metrics import compute_metrics

    stats = {"wallets": 0, "scored": 0, "ranked": 0}
    rows = []
    snaps = []
    now = now_ms()
    # calculo em sessao de leitura (sem lock de escrita). Wallets com menos
    # de min_cycles posicoes nao podem ser pontuadas: nao geram snapshot.
    with session_scope() as session:
        by_wallet: dict[int, list] = {}
        for p in session.scalars(select(WalletPosition)):
            by_wallet.setdefault(p.wallet_id, []).append(p)
        eligible = [i for i, ps in by_wallet.items() if len(ps) >= min_cycles]
        wallets = session.scalars(
            select(Wallet).where(Wallet.is_bot == False)  # noqa: E712
            .where(Wallet.id.in_(eligible))
        ).all() if eligible else []
        for w in wallets:
            stats["wallets"] += 1
            positions = by_wallet[w.id]
            cycles = [CycleResult(
                mint=p.mint, opened_ms=p.opened_ms, closed_ms=p.closed_ms,
                qty_bought=0, qty_sold=0, spent_sol=p.cost_basis_sol or 0,
                proceeds_sol=0, realized_pnl_sol=p.realized_pnl_sol,
                cost_basis_known=p.cost_basis_known,
                holding_ms=(p.closed_ms - p.opened_ms) if p.closed_ms else None,
                closed=p.status == "closed",
            ) for p in positions]
            m = compute_metrics(cycles)
            sc = trader_score(m)
            # OUT-OF-SAMPLE: so ciclos abertos APOS a descoberta. A wallet
            # foi escolhida por ter comprado vencedores; pontuar nos mesmos
            # trades infla o score (viés de selecao). Esta e' a evidencia
            # honesta de skill persistente.
            oos_cycles = [c for c in cycles if c.opened_ms
                          and c.opened_ms >= (w.first_seen_ms or 0)]
            m_oos = compute_metrics(oos_cycles)
            sc_oos = trader_score(m_oos)
            if sc is not None:
                stats["scored"] += 1
            if sc_oos is not None:
                stats["scored_oos"] = stats.get("scored_oos", 0) + 1
            rows.append((w.id, m, sc))
            snaps.append(WalletSnapshot(
                wallet_id=w.id, ts=now,
                metrics={
                    "n_cycles": m.n_cycles, "n_wins": m.n_wins,
                    "realized_pnl_sol": m.realized_pnl_sol, "roi": m.roi,
                    "win_rate_lcb": m.win_rate_lcb,
                    "expectancy_lcb_sol": m.expectancy_lcb_sol,
                    "profit_factor": m.profit_factor,
                    "max_drawdown_pct": m.max_drawdown_pct,
                    "consistency_weeks": m.consistency_weeks,
                    "avg_holding_s": m.avg_holding_s,
                    "top1_share": m.top1_share,
                    "trader_score": sc,
                    "oos_n_cycles": m_oos.n_cycles,
                    "oos_realized_pnl_sol": m_oos.realized_pnl_sol,
                    "oos_win_rate_lcb": m_oos.win_rate_lcb,
                    "oos_expectancy_lcb_sol": m_oos.expectancy_lcb_sol,
                    "oos_trader_score": sc_oos,
                },
            ))

    ranked = sorted(
        [(wid, m, s) for wid, m, s in rows if s is not None and m.n_cycles >= MIN_CYCLES],
        key=lambda x: x[2], reverse=True)
    with write_session() as session:
        session.add_all(snaps)
        for i, (wid, m, sc) in enumerate(ranked, start=1):
            stats["ranked"] += 1
            session.add(WalletRanking(
                wallet_id=wid, ts=now, scope=scope, scope_key=scope_key,
                rank=i, score=sc,
                metrics={"pnl": m.realized_pnl_sol, "win_rate_lcb": m.win_rate_lcb,
                         "expectancy_lcb": m.expectancy_lcb_sol,
                         "n_cycles": m.n_cycles},
            ))
    return stats


def persistence_test(session, scope: str = "overall") -> dict | None:
    """Teste de persistencia de skill (plano G5).

    Spearman rank entre scores em dois timestamps consecutivos de ranking.
    rho > 0 com p < 0.05 => score tem poder preditivo. Senao, reporta isso.
    """
    from ..models.wallet import WalletRanking as WR
    ts_list = session.scalars(
        select(WR.ts).where(WR.scope == scope).distinct()
        .order_by(WR.ts.desc()).limit(2)
    ).all()
    if len(ts_list) < 2:
        return None
    t_new, t_old = ts_list

    old = dict(session.execute(
        select(WR.wallet_id, WR.score).where(WR.scope == scope, WR.ts == t_old)).all())
    new = dict(session.execute(
        select(WR.wallet_id, WR.score).where(WR.scope == scope, WR.ts == t_new)).all())
    common = set(old) & set(new)
    if len(common) < 10:
        return None
    a = np.array([old[w] for w in common])
    b = np.array([new[w] for w in common])
    rho, p = st.spearmanr(a, b)
    return {"n_wallets": len(common), "spearman_rho": float(rho),
            "p_value": float(p), "predictive": bool(p < 0.05 and rho > 0)}
