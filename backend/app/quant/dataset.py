"""Dataset do Quant Lab: features as_of do candidato + label triple-barrier.

Cada amostra = um CandidateEvent com Match avaliado e Label computado.
Todas as features sao as_of=ts do candidato (calculadas no Match Engine
com dados passados apenas) - sem look-ahead por construcao.

y = 1 se outcome == 'tp' (bater take-profit antes do stop). 'sl' e
'timeout' com retorno <= 0 contam como 0; 'timeout' com retorno > 0
conta como... ainda 0 para p_tp - a probabilidade que importa para o
EV do trade e' "bate TP antes do SL/horizonte", que e' o que a execucao
colhe.
"""

from __future__ import annotations

import math

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.signal import LABEL_VERSION, CandidateEvent, Label, Match

FEATURES = [
    "coin_score", "trader_score_avg", "n_eff", "timing_score",
    "signal_score", "n_wallets",
    "log_liquidity_usd", "log_mcap_usd", "age_hours",
    "ret_5m", "ret_30m", "ret_1h",
    "buy_sell_ratio_m5", "vol_15m",
]
FEATURE_VERSION = "quant_v1"


def _num(v) -> float | None:
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _log(v) -> float | None:
    f = _num(v)
    return math.log10(f) if f and f > 0 else None


def feature_row(match: Match, cand: CandidateEvent) -> list[float | None]:
    ctx = cand.context or {}
    return [
        _num(match.coin_score), _num(match.trader_score_avg),
        _num(match.n_eff), _num(match.timing_score),
        _num(match.signal_score), _num(match.n_wallets),
        _log(ctx.get("liquidity_usd")), _log(ctx.get("mcap_usd")),
        _num(ctx.get("age_hours")),
        _num(ctx.get("ret_5m")), _num(ctx.get("ret_30m")),
        _num(ctx.get("ret_1h")), _num(ctx.get("buy_sell_ratio_m5")),
        _num(ctx.get("vol_15m")),
    ]


def build_dataset(session: Session) -> dict:
    """Retorna {X (n,k com NaN), y, ids, ts} ordenado por ts do candidato."""
    rows = session.execute(
        select(CandidateEvent, Match, Label)
        .join(Match, Match.candidate_id == CandidateEvent.id)
        .join(Label, Label.candidate_id == CandidateEvent.id)
        .where(Label.version == LABEL_VERSION)
        .where(CandidateEvent.feature_version == "coin_v2")
        .order_by(CandidateEvent.ts.asc())).all()
    X, y, ids, ts = [], [], [], []
    for cand, match, lab in rows:
        X.append(feature_row(match, cand))
        y.append(1 if lab.outcome == "tp" else 0)
        ids.append(cand.id)
        ts.append(cand.ts)
    n = len(X)
    Xa = np.array(
        [[v if v is not None else np.nan for v in row] for row in X],
        dtype=float).reshape(n, len(FEATURES))
    return {"X": Xa, "y": np.array(y, dtype=int), "candidate_ids": ids,
            "ts": np.array(ts, dtype=np.int64), "n": n}
