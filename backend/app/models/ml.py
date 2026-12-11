"""Modelos de aprendizado: versoes, predicoes, estrategias, backtests."""

from __future__ import annotations

from sqlalchemy import JSON, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class FeatureDefinition(Base):
    __tablename__ = "feature_definitions"
    __table_args__ = (UniqueConstraint("name", "version", name="uq_feature_def"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(32))
    definition: Mapped[dict] = mapped_column(JSON)  # formula, inputs, janela


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    created_ms: Mapped[int] = mapped_column(Integer)
    algorithm: Mapped[str] = mapped_column(String(32))  # logistic | hgb | rf | beta_baseline | ensemble
    features: Mapped[dict | None] = mapped_column(JSON)
    hyperparams: Mapped[dict | None] = mapped_column(JSON)
    metrics: Mapped[dict | None] = mapped_column(JSON)  # brier, logloss, ece, ev_oos...
    calibration: Mapped[dict | None] = mapped_column(JSON)
    data_hash: Mapped[str | None] = mapped_column(String(64))
    artifact_path: Mapped[str | None] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(16), default="candidate")  # candidate | approved | retired
    notes: Mapped[str | None] = mapped_column(Text)


class ModelPrediction(Base):
    __tablename__ = "model_predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[int] = mapped_column(Integer)
    model_version_id: Mapped[int] = mapped_column(ForeignKey("model_versions.id"))
    subject_type: Mapped[str] = mapped_column(String(16))  # candidate | match
    subject_id: Mapped[int] = mapped_column(Integer)
    p_tp: Mapped[float | None] = mapped_column(Float)
    p_sl: Mapped[float | None] = mapped_column(Float)
    p_to: Mapped[float | None] = mapped_column(Float)
    ev_usd: Mapped[float | None] = mapped_column(Float)
    ev_lcb_usd: Mapped[float | None] = mapped_column(Float)
    features_hash: Mapped[str | None] = mapped_column(String(64))
    calibrated: Mapped[bool] = mapped_column(default=False)


class Strategy(Base):
    __tablename__ = "strategies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    params: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="draft")  # draft | testing | approved | retired
    created_ms: Mapped[int] = mapped_column(Integer)


class BacktestRun(Base):
    __tablename__ = "backtest_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    strategy_id: Mapped[int | None] = mapped_column(ForeignKey("strategies.id"))
    model_version_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id"))
    ts: Mapped[int] = mapped_column(Integer)
    config: Mapped[dict | None] = mapped_column(JSON)  # walk-forward windows, embargo...
    metrics: Mapped[dict | None] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(16), default="running")  # running | done | failed
