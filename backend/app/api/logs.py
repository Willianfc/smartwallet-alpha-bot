"""Consulta de logs, alertas, eventos de risco e auditoria."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..models.system import Alert, AuditLog, RiskEvent, SystemLog
from .deps import db_session

router = APIRouter(prefix="/api", tags=["logs"])


@router.get("/system-logs")
def system_logs(
    level: str | None = Query(default=None),
    limit: int = Query(default=200, le=1000),
    session: Session = Depends(db_session),
) -> dict:
    q = select(SystemLog).order_by(desc(SystemLog.id)).limit(limit)
    if level:
        q = q.where(SystemLog.level == level.upper())
    rows = session.scalars(q).all()
    return {
        "items": [
            {"id": r.id, "ts": r.ts, "level": r.level, "logger": r.logger,
             "message": r.message, "context": r.context}
            for r in rows
        ]
    }


@router.get("/alerts")
def alerts(limit: int = Query(default=100, le=500), session: Session = Depends(db_session)) -> dict:
    rows = session.scalars(select(Alert).order_by(desc(Alert.id)).limit(limit)).all()
    return {"items": [
        {"id": r.id, "ts": r.ts, "level": r.level, "code": r.code,
         "message": r.message, "acked": r.acked}
        for r in rows
    ]}


@router.get("/risk-events")
def risk_events(limit: int = Query(default=100, le=500), session: Session = Depends(db_session)) -> dict:
    rows = session.scalars(select(RiskEvent).order_by(desc(RiskEvent.id)).limit(limit)).all()
    return {"items": [
        {"id": r.id, "ts": r.ts, "severity": r.severity, "code": r.code,
         "detail": r.detail, "action_taken": r.action_taken}
        for r in rows
    ]}


@router.get("/audit-log")
def audit_log(limit: int = Query(default=100, le=500), session: Session = Depends(db_session)) -> dict:
    rows = session.scalars(select(AuditLog).order_by(desc(AuditLog.id)).limit(limit)).all()
    return {"items": [
        {"id": r.id, "ts": r.ts, "actor": r.actor, "action": r.action,
         "subject": r.subject, "old_value": r.old_value, "new_value": r.new_value}
        for r in rows
    ]}
