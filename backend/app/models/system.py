"""Modelos de sistema: risco, logs, auditoria, settings, alertas, API budget."""

from __future__ import annotations

from sqlalchemy import JSON, Float, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class RiskEvent(Base):
    __tablename__ = "risk_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[int] = mapped_column(Integer)
    severity: Mapped[str] = mapped_column(String(16))  # info | warn | critical
    code: Mapped[str] = mapped_column(String(64))
    detail: Mapped[dict | None] = mapped_column(JSON)
    action_taken: Mapped[str | None] = mapped_column(String(64))


class ApiEvent(Base):
    __tablename__ = "api_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[int] = mapped_column(Integer)
    integration: Mapped[str] = mapped_column(String(32))
    endpoint: Mapped[str | None] = mapped_column(String(128))
    status_code: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(String(512))
    rate_limit_remaining: Mapped[int | None] = mapped_column(Integer)


class ApiBudget(Base):
    __tablename__ = "api_budget"
    __table_args__ = (UniqueConstraint("integration", "window_start", name="uq_api_budget"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    integration: Mapped[str] = mapped_column(String(32))
    window_start: Mapped[int] = mapped_column(Integer)
    window_seconds: Mapped[int] = mapped_column(Integer)
    used: Mapped[int] = mapped_column(Integer, default=0)
    budget: Mapped[int | None] = mapped_column(Integer)


class SystemLog(Base):
    __tablename__ = "system_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[int] = mapped_column(Integer)
    level: Mapped[str] = mapped_column(String(16))
    logger: Mapped[str | None] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    context: Mapped[dict | None] = mapped_column(JSON)


class Setting(Base):
    """Configuracoes nao-secretas editaveis pelo painel.

    Segredos NUNCA entram aqui - somente variaveis de ambiente/arquivos.
    """

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    value_type: Mapped[str] = mapped_column(String(16), default="str")  # str | int | float | bool | json
    group: Mapped[str] = mapped_column(String(32), default="general")
    updated_ms: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[str | None] = mapped_column(String(32))


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[int] = mapped_column(Integer)
    actor: Mapped[str] = mapped_column(String(32), default="local")
    action: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str | None] = mapped_column(String(128))
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[int] = mapped_column(Integer)
    level: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(64))
    message: Mapped[str] = mapped_column(Text)
    sent_channel: Mapped[str | None] = mapped_column(String(32))
    acked: Mapped[bool] = mapped_column(default=False)
