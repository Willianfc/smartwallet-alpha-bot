"""Backtest honesto + Monte Carlo + ablacao (plano.md B.12/B.13).

Replay OOS: o ultimo fold do walk-forward e' usado como periodo de teste;
para cada candidato do periodo, decide-se entrada por EV_estimado > margem
e o PnL realizado vem do Label (return_net x position_size) - nunca de
precos inventados.

Baseline: 'always_enter' no mesmo periodo -> mostra se o modelo agrega
algo acima de entrar em tudo.

Monte Carlo: bootstrap das sequencias de PnL -> IC90 da media e P(lucro>0).
Nao e' promessa; e' quantificacao de incerteza com o que se tem.

Ablacao: permutation importance no periodo OOS (delta de Brier) - diz
quais features sustentam a discriminacao, com amostra pequena reportada
como ruidosa.
"""

from __future__ import annotations

import numpy as np

from . import model as qm


def ev_gate(p_tp: np.ndarray, tp_usd: float, sl_usd: float,
            costs_usd: float, margin_usd: float) -> np.ndarray:
    ev = p_tp * tp_usd - (1 - p_tp) * sl_usd - costs_usd
    return ev > margin_usd


def replay(y: np.ndarray, ret_net: np.ndarray, p_tp: np.ndarray,
           position_usd: float, tp_usd: float, sl_usd: float,
           costs_usd: float, margin_usd: float) -> dict:
    """Decide entradas por EV e soma PnL dos rotulados."""
    enter = ev_gate(p_tp, tp_usd, sl_usd, costs_usd, margin_usd)
    pnl = ret_net[enter] * position_usd
    base_pnl = ret_net * position_usd
    return {
        "n_candidates": int(len(y)),
        "n_entries": int(enter.sum()),
        "total_pnl_usd": round(float(pnl.sum()), 4),
        "mean_pnl_usd": round(float(pnl.mean()), 4) if len(pnl) else None,
        "win_rate": round(float((ret_net[enter] > 0).mean()), 4)
        if enter.sum() else None,
        "baseline_always_enter": {
            "n_entries": int(len(y)),
            "total_pnl_usd": round(float(base_pnl.sum()), 4),
            "mean_pnl_usd": round(float(base_pnl.mean()), 4)
            if len(base_pnl) else None,
            "win_rate": round(float((ret_net > 0).mean()), 4)
            if len(ret_net) else None,
        },
        "pnl_seq": [round(float(x), 4) for x in pnl],
    }


def monte_carlo(pnl_seq: list[float], n_sims: int = 5000,
                seed: int = 7) -> dict | None:
    """Bootstrap da sequencia de PnL -> IC90 e P(total > 0)."""
    if len(pnl_seq) < 5:
        return None
    rng = np.random.default_rng(seed)
    arr = np.asarray(pnl_seq, dtype=float)
    idx = rng.integers(0, len(arr), size=(n_sims, len(arr)))
    totals = arr[idx].sum(axis=1)
    return {
        "n_sims": n_sims,
        "total_p5": round(float(np.percentile(totals, 5)), 4),
        "total_p50": round(float(np.percentile(totals, 50)), 4),
        "total_p95": round(float(np.percentile(totals, 95)), 4),
        "p_total_positive": round(float((totals > 0).mean()), 4),
    }


def ablation(pipe, X: np.ndarray, y: np.ndarray,
             feature_names: list[str], seed: int = 7,
             n_repeats: int = 5) -> dict | None:
    """Permutation importance via piora de Brier no periodo OOS."""
    if X is None or len(y) < 20 or len(np.unique(y)) < 2:
        return None
    rng = np.random.default_rng(seed)
    base_p = np.clip(pipe.predict_proba(X)[:, 1], 1e-6, 1 - 1e-6)
    base_brier = float(np.mean((base_p - y) ** 2))
    out = {}
    for j, name in enumerate(feature_names):
        deltas = []
        for _ in range(n_repeats):
            Xp = X.copy()
            Xp[:, j] = Xp[rng.permutation(len(Xp)), j]
            p = np.clip(pipe.predict_proba(Xp)[:, 1], 1e-6, 1 - 1e-6)
            deltas.append(float(np.mean((p - y) ** 2)) - base_brier)
        out[name] = round(float(np.mean(deltas)), 5)
    return {"base_brier": round(base_brier, 4),
            "importance_brier_delta": out}
