"""Sensibilidade das barreiras TP/SL/slippage (diagnostico, NAO otimizacao).

Para cada candidato com preco de entrada e caminho forward completo
(snapshots), avalia o resultado liquido sob uma grade de barreiras fixas.
Serve para responder: "com estes custos, QUALQUER barreira da grade tem
expectativa positiva ao entrar em todos os candidatos?" Escolher o melhor
ponto da grade e' overfitting - o relatorio mostra erro-padrao e n, e o
resultado e' um piso de realismo, nao uma estrategia.
"""

from __future__ import annotations

import math

from sqlalchemy import select

from ..coin_engine.features import price_series
from ..database import session_scope
from ..models.signal import CandidateEvent
from ..models.token import Token
from ..services import settings_service as svc
from .labels import COVERAGE_MAX_GAP_MS, ENTRY_GRACE_MS, _entry_price

TP_GRID = (0.05, 0.10, 0.20, 0.30)
SL_GRID = (0.05, 0.10, 0.15, 0.20)


def _outcome(path: list[tuple[int, float]], entry: float, tp: float,
             sl: float, slip: float, end_ts: int) -> float | None:
    """Retorno liquido de uma barreira; None se caminho incompleto."""
    eff = entry * (1 + slip)
    tp_l, sl_l = eff * (1 + tp), eff * (1 - sl)
    for _, p in path:
        if p <= sl_l:
            return p * (1 - slip) / eff - 1
        if p >= tp_l:
            return tp_l * (1 - slip) / eff - 1
    if end_ts - path[-1][0] > COVERAGE_MAX_GAP_MS:
        return None
    return path[-1][1] * (1 - slip) / eff - 1


def run(limit: int = 3000) -> dict:
    from time import time
    now = int(time() * 1000)
    with session_scope() as s:
        slip = svc.get_value(s, "slippage_est_bps", 150) / 10_000
        horizon = svc.get_value(s, "time_stop_minutes", 60) * 60_000
        cands = s.execute(
            select(CandidateEvent.id, CandidateEvent.ts, Token.id)
            .join(Token, Token.mint == CandidateEvent.mint)
            .where(CandidateEvent.ts <= now - horizon - ENTRY_GRACE_MS)
            .order_by(CandidateEvent.ts.desc()).limit(limit)).all()
        paths = []
        for _, ts, tid in cands:
            entry, ets = _entry_price(s, tid, ts)
            if entry is None:
                continue
            path = [(t, p) for t, p in
                    price_series(s, tid, ets, ets + horizon) if t > ets]
            if path:
                paths.append((entry, path, ets + horizon))
    grid = []
    for tp in TP_GRID:
        for sl in SL_GRID:
            rets = [r for r in (_outcome(p, e, tp, sl, slip, end)
                                for e, p, end in paths) if r is not None]
            n = len(rets)
            if n < 2:
                continue
            m = sum(rets) / n
            sd = math.sqrt(sum((r - m) ** 2 for r in rets) / (n - 1))
            grid.append({
                "tp": tp, "sl": sl, "n": n,
                "win_rate": round(sum(r > 0 for r in rets) / n, 4),
                "mean_net_ret": round(m, 5),
                "stderr": round(sd / math.sqrt(n), 5),
                "required_win_rate": round(sl / (tp + sl), 4)})
    return {"slippage_bps_each_way": slip * 1e4, "round_trip_cost":
            round(2 * slip, 4), "horizon_min": horizon / 60_000,
            "n_candidates_with_path": len(paths), "grid": grid,
            "note": "entrar em TODOS os candidatos; diagnostico de custo, "
                    "nao de estrategia. Melhor celula da grade = overfit."}
