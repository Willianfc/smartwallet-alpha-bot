"""Servico do Quant Lab: ciclo de treino, promocao e inferencia.

- train_cycle(): rotula candidatos maduros -> dataset -> walk-forward ->
  fit final -> ModelVersion('candidate') + BacktestRun + ModelPrediction
  dos candidatos OOS. Nada e' aprovado automaticamente.
- promote(): so aprova se passar nos gates quantitativos (OOS real, nao
  treino). Sem gate, sem p_tp, sem modo real - e' o que o plano pede.
- predict(): usado pelo Match Engine; retorna None quando nao ha modelo
  aprovado -> o match registra 'ev_not_estimated' como hoje.
"""

from __future__ import annotations

import hashlib
import logging
import pickle
from pathlib import Path

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.time import now_ms
from ..database import write_session
from ..models.ml import BacktestRun, FeatureDefinition, ModelPrediction, ModelVersion
from ..models.signal import CandidateEvent, Label, Match
from ..services import settings_service as svc
from . import backtest as qb
from . import dataset as qd
from . import labels as ql
from . import model as qm

logger = logging.getLogger(__name__)

_model_cache: dict = {}


def _artifacts_dir() -> Path:
    from ..config import get_settings
    p = Path(get_settings().data_dir) / "models"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _register_features(session: Session) -> None:
    if session.scalar(select(FeatureDefinition.id).where(
            FeatureDefinition.version == qd.FEATURE_VERSION)):
        return
    with write_session() as ws:
        for name in qd.FEATURES:
            ws.add(FeatureDefinition(
                name=name, version=qd.FEATURE_VERSION,
                definition={"source": "candidate.context+match",
                            "as_of": "candidate_ts"}))


def train_cycle(session: Session) -> dict:
    """Um ciclo completo: rotula -> dataset -> walk-forward -> persiste."""
    lab_stats = ql.label_pending_candidates()
    _register_features(session)
    ds = qd.build_dataset(session)
    out: dict = {"labels": lab_stats, "dataset_n": ds["n"]}
    if ds["n"] == 0:
        out["status"] = "no_data"
        return out

    wf = qm.walk_forward(ds["X"], ds["y"],
                         n_folds=svc.get_value(session, "quant_wf_folds", 4))
    out["walk_forward"] = {"status": wf["status"], "n": wf["n"],
                           "auc_oos": wf.get("auc_oos"),
                           "brier_oos": wf.get("brier_oos"),
                           "oos_n": wf.get("oos_n")}
    if wf["status"] != "ok":
        with write_session() as ws:
            ws.add(BacktestRun(ts=now_ms(), status="done",
                               config={"feature_version": qd.FEATURE_VERSION},
                               metrics={"status": wf["status"], "n": ds["n"]}))
        out["status"] = wf["status"]
        return out

    # fit final em TODO o historico (metricas ja medidas OOS)
    if len(np.unique(ds["y"])) < 2:
        out["status"] = "single_class"
        return out
    pipe = qm._make_pipeline().fit(ds["X"], ds["y"])
    imput_medians = pipe.named_steps["impute"].statistics_.tolist()

    # replay OOS: ultimo fold como periodo de teste
    ok_folds = [f for f in wf["folds"] if "train_n" in f]
    oos_mask = np.zeros(ds["n"], dtype=bool)
    if ok_folds:
        oos_start = ok_folds[-1]["train_n"]
        oos_mask[oos_start:] = True
    y_oos, X_oos = ds["y"][oos_mask], ds["X"][oos_mask]
    p_oos = np.clip(pipe.predict_proba(X_oos)[:, 1], 1e-6, 1 - 1e-6) \
        if len(y_oos) else np.array([])

    amount = svc.get_value(session, "position_size_usd", 2.0)
    tp_u = svc.get_value(session, "take_profit_usd", 0.05)
    sl_u = svc.get_value(session, "stop_loss_max_usd", 0.30)
    slip = svc.get_value(session, "slippage_est_bps", 150) / 10_000
    costs = amount * 2 * slip + svc.get_value(session, "fee_est_usd", 0.01)
    margin = svc.get_value(session, "ev_margin_usd", 0.0)

    rets = np.array([
        lab.return_net if lab.return_net is not None else np.nan
        for lab in session.scalars(
            select(Label).where(Label.candidate_id.in_(
                np.array(ds["candidate_ids"])[oos_mask].tolist()))).all()
    ]) if oos_mask.any() else np.array([])
    replay = None
    if len(y_oos) and len(rets) == len(y_oos) and not np.isnan(rets).all():
        rets = np.nan_to_num(rets, nan=0.0)
        replay = qb.replay(y_oos, rets, p_oos, amount, tp_u, sl_u,
                           costs, margin)
        mc = qb.monte_carlo(replay.pop("pnl_seq"))
        replay["monte_carlo"] = mc
    abl = qb.ablation(pipe, X_oos, y_oos, qd.FEATURES) if len(y_oos) else None

    base_rate = float(ds["y"].mean())
    metrics = {**{k: wf.get(k) for k in
                  ("status", "n", "n_folds", "oos_n", "auc_oos",
                   "brier_oos", "logloss_oos", "ece_oos")},
               "base_rate": round(base_rate, 4),
               "baseline_brier_oos": _baseline_brier(y_oos) if len(y_oos) else None,
               "replay": replay, "ablation": abl, "folds": wf["folds"]}

    mv_fields = dict(
        name=f"p_tp_{qd.FEATURE_VERSION}", created_ms=now_ms(),
        algorithm="logistic",
        features={"names": qd.FEATURES, "version": qd.FEATURE_VERSION},
        hyperparams={"C": 1.0, "class_weight": "balanced",
                     "impute_medians": imput_medians,
                     "base_rate": base_rate, "n_train": ds["n"]},
        metrics=metrics,
        calibration={"method": "logistic_sigmoid",
                     "ece_oos": wf.get("ece_oos")},
        data_hash=hashlib.sha256(ds["X"].tobytes() + ds["y"].tobytes()
                                 ).hexdigest()[:32],
        status="candidate")
    with write_session() as ws:
        mv = ModelVersion(**mv_fields)
        ws.add(mv)
        ws.flush()
        path = _artifacts_dir() / f"p_tp_v{mv.id}.pkl"
        path.write_bytes(pickle.dumps(pipe))
        mv.artifact_path = str(path)
        ws.add(BacktestRun(
            ts=now_ms(), model_version_id=mv.id, status="done",
            config={"kind": "walk_forward_replay",
                    "folds": wf["n_folds"],
                    "feature_version": qd.FEATURE_VERSION},
            metrics={"replay": replay, "wf": out["walk_forward"]}))
        _persist_predictions(ws, mv, pipe, ds)
        mv_id = mv.id
    out["status"] = "trained"
    out["model_version_id"] = mv_id
    return out


def _baseline_brier(y: np.ndarray) -> float | None:
    if not len(y):
        return None
    return round(float(np.mean((y.mean() - y) ** 2)), 4)


def _persist_predictions(session: Session, mv: ModelVersion, pipe,
                         ds: dict) -> None:
    p_all = np.clip(pipe.predict_proba(ds["X"])[:, 1], 1e-6, 1 - 1e-6)
    for cid, p in zip(ds["candidate_ids"], p_all):
        session.add(ModelPrediction(
            ts=now_ms(), model_version_id=mv.id,
            subject_type="candidate", subject_id=int(cid),
            p_tp=round(float(p), 4), calibrated=True,
            features_hash=mv.data_hash))


def promotion_gates(mv: ModelVersion) -> tuple[bool, list[str]]:
    """Gates quantitativos para aprovar um modelo (plano.md B.14)."""
    m = mv.metrics or {}
    reasons = []
    if m.get("status") != "ok":
        reasons.append("no_oos_metrics")
    oos_n = m.get("oos_n") or 0
    if oos_n < 30:
        reasons.append(f"oos_n_low:{oos_n}<30")
    auc = m.get("auc_oos")
    if auc is None or auc <= 0.55:
        reasons.append(f"auc_oos_low:{auc}")
    bb, b = m.get("baseline_brier_oos"), m.get("brier_oos")
    if bb is None or b is None or b >= bb:
        reasons.append("brier_not_better_than_baseline")
    mc = (m.get("replay") or {}).get("monte_carlo")
    if mc is None or mc.get("p_total_positive", 0) < 0.90:
        reasons.append("mc_p_positive_low")
    return (not reasons), reasons


def promote(session: Session, model_id: int) -> tuple[bool, list[str]]:
    mv = session.get(ModelVersion, model_id)
    if not mv:
        return False, ["model_not_found"]
    ok, reasons = promotion_gates(mv)
    if not ok:
        return False, reasons
    for other in session.scalars(select(ModelVersion).where(
            ModelVersion.name == mv.name).where(
            ModelVersion.status == "approved")):
        other.status = "retired"
    mv.status = "approved"
    _model_cache.clear()
    return True, []


def _load_approved(session: Session):
    mv = session.scalar(
        select(ModelVersion).where(ModelVersion.status == "approved")
        .order_by(ModelVersion.created_ms.desc()).limit(1))
    if not mv or not mv.artifact_path:
        return None, None
    if mv.id not in _model_cache:
        try:
            _model_cache[mv.id] = pickle.loads(
                Path(mv.artifact_path).read_bytes())
        except Exception:
            return None, None
    return mv, _model_cache[mv.id]


def predict(session: Session, match: Match,
            cand: CandidateEvent) -> dict | None:
    """p_tp e p_tp_lcb para um candidato; None se nao ha modelo aprovado."""
    mv, pipe = _load_approved(session)
    if mv is None or pipe is None:
        return None
    row = np.array([[v if v is not None else np.nan
                     for v in qd.feature_row(match, cand)]])
    p = float(np.clip(pipe.predict_proba(row)[:, 1][0], 1e-6, 1 - 1e-6))
    p = min(0.9999, max(0.0001, round(p, 4)))
    hp = mv.hyperparams or {}
    base, n_tr = hp.get("base_rate") or 0.5, hp.get("n_train") or 0
    w = n_tr / (n_tr + qm.PRIOR_SHRINK)
    p_lcb = min(0.9999, max(0.0001, base + w * (p - base)))
    amount = svc.get_value(session, "position_size_usd", 2.0)
    tp_u = svc.get_value(session, "take_profit_usd", 0.05)
    sl_u = svc.get_value(session, "stop_loss_max_usd", 0.30)
    costs = amount * 2 * (svc.get_value(session, "slippage_est_bps", 150)
                          / 10_000) + svc.get_value(session, "fee_est_usd", 0.01)
    ev = p * tp_u - (1 - p) * sl_u - costs
    ev_lcb = p_lcb * tp_u - (1 - p_lcb) * sl_u - costs
    return {"model_version_id": mv.id, "p_tp": round(p, 4),
            "p_tp_lcb": round(float(p_lcb), 4),
            "ev_net_usd": round(ev, 4), "ev_lcb_usd": round(float(ev_lcb), 4)}
