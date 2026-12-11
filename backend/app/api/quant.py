"""API do Quant Lab: treino, modelos, promocao, backtests."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import session_scope, write_session
from ..models.ml import BacktestRun, ModelPrediction, ModelVersion
from ..models.signal import CandidateEvent, Label
from ..quant import service as qsvc
from .deps import Auth, DbSession

router = APIRouter(prefix="/api/quant", tags=["quant"])


@router.post("/train", dependencies=[Auth])
def train() -> dict:
    """Um ciclo: rotula candidatos -> dataset -> walk-forward -> modelo."""
    with session_scope() as session:
        return qsvc.train_cycle(session)


@router.post("/labels/run", dependencies=[Auth])
def run_labels() -> dict:
    return qsvc.ql.label_pending_candidates()


@router.get("/models")
def list_models(session: Session = DbSession) -> dict:
    models = session.scalars(
        select(ModelVersion).order_by(ModelVersion.created_ms.desc())
        .limit(50)).all()
    return {"models": [{
        "id": m.id, "name": m.name, "algorithm": m.algorithm,
        "created_ms": m.created_ms, "status": m.status,
        "metrics": m.metrics, "calibration": m.calibration,
        "data_hash": m.data_hash,
    } for m in models]}


@router.post("/models/{model_id}/promote", dependencies=[Auth])
def promote(model_id: int) -> dict:
    """Aprova um modelo SOMENTE se passar nos gates quantitativos."""
    with write_session() as session:
        ok, reasons = qsvc.promote(session, model_id)
        mv = session.get(ModelVersion, model_id)
        if not mv:
            raise HTTPException(404, "modelo nao encontrado")
        return {"approved": ok, "reasons": reasons,
                "model_status": mv.status}


@router.get("/models/{model_id}/predictions")
def predictions(model_id: int, limit: int = 100,
                session: Session = DbSession) -> dict:
    rows = session.scalars(
        select(ModelPrediction)
        .where(ModelPrediction.model_version_id == model_id)
        .order_by(ModelPrediction.ts.desc()).limit(min(limit, 500))).all()
    return {"predictions": [{
        "id": p.id, "ts": p.ts, "subject_id": p.subject_id,
        "p_tp": p.p_tp, "ev_usd": p.ev_usd, "calibrated": p.calibrated,
    } for p in rows]}


@router.get("/backtests")
def backtests(session: Session = DbSession) -> dict:
    rows = session.scalars(
        select(BacktestRun).order_by(BacktestRun.ts.desc()).limit(30)).all()
    return {"backtests": [{
        "id": b.id, "ts": b.ts, "status": b.status,
        "model_version_id": b.model_version_id,
        "config": b.config, "metrics": b.metrics,
    } for b in rows]}


@router.get("/sensitivity")
async def sensitivity() -> dict:
    """Grade TP x SL com custos atuais, entrando em todos os candidatos."""
    import asyncio
    from ..quant import sensitivity as qs
    return await asyncio.to_thread(qs.run)


@router.get("/dataset")
def dataset_info(session: Session = DbSession) -> dict:
    n_cand = session.scalar(select(func.count(CandidateEvent.id))) or 0
    n_lab = session.scalar(select(func.count(Label.id))) or 0
    outcomes = dict(session.execute(
        select(Label.outcome, func.count()).group_by(Label.outcome)).all())
    return {"candidates": n_cand, "labeled": n_lab,
            "outcomes": outcomes,
            "min_train_samples": qsvc.qm.MIN_TRAIN}
