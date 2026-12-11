"""Modelos de decisao: candidatos, matches, sinais, labels."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class CandidateEvent(Base):
    """Toda avaliacao do Match Engine (aprovada E rejeitada).

    Sem candidatos rejeitados nao ha amostra nao enviesada para treino.
    """

    __tablename__ = "candidate_events"
    __table_args__ = (Index("ix_candidates_mint_ts", "mint", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mint: Mapped[str] = mapped_column(String(64))
    ts: Mapped[int] = mapped_column(Integer)
    feature_version: Mapped[str | None] = mapped_column(String(32))
    context: Mapped[dict | None] = mapped_column(JSON)  # features no t_decisao (as_of)
    detection_lag_ms: Mapped[int | None] = mapped_column(Integer)


class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (Index("ix_matches_mint_ts", "mint", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_id: Mapped[int | None] = mapped_column(ForeignKey("candidate_events.id"))
    mint: Mapped[str] = mapped_column(String(64))
    ts: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(24))  # opportunity | watchlist | match_confirmed | entry_authorized | entry_rejected
    coin_score: Mapped[float | None] = mapped_column(Float)
    trader_score_avg: Mapped[float | None] = mapped_column(Float)
    n_wallets: Mapped[int | None] = mapped_column(Integer)
    n_eff: Mapped[float | None] = mapped_column(Float)  # confirmacoes independentes efetivas
    timing_score: Mapped[float | None] = mapped_column(Float)
    signal_score: Mapped[float | None] = mapped_column(Float)
    p_tp: Mapped[float | None] = mapped_column(Float)
    p_tp_lcb: Mapped[float | None] = mapped_column(Float)
    required_win_rate: Mapped[float | None] = mapped_column(Float)  # p*
    ev_net_usd: Mapped[float | None] = mapped_column(Float)
    ev_lcb_usd: Mapped[float | None] = mapped_column(Float)
    model_version_id: Mapped[int | None] = mapped_column(ForeignKey("model_versions.id"))
    reasons: Mapped[dict | None] = mapped_column(JSON)


class MatchWallet(Base):
    """Wallets que confirmaram um match, com peso e decaimento no momento."""

    __tablename__ = "match_wallets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int] = mapped_column(ForeignKey("matches.id"), index=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    trader_score: Mapped[float | None] = mapped_column(Float)
    weight: Mapped[float | None] = mapped_column(Float)
    event_ts: Mapped[int | None] = mapped_column(Integer)


class Signal(Base):
    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match_id: Mapped[int | None] = mapped_column(ForeignKey("matches.id"))
    ts: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(16))  # enter | exit | none
    state: Mapped[str] = mapped_column(String(24))
    reasons: Mapped[dict | None] = mapped_column(JSON)


class SignalReason(Base):
    __tablename__ = "signal_reasons"
    __table_args__ = (Index("ix_signal_reasons_subject", "subject_type", "subject_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    subject_type: Mapped[str] = mapped_column(String(16))  # candidate | match | signal | order | position
    subject_id: Mapped[int] = mapped_column(Integer)
    code: Mapped[str] = mapped_column(String(64))
    detail: Mapped[str | None] = mapped_column(String(256))


LABEL_VERSION = "tb_v3"


class Label(Base):
    """Resultado triple-barrier de um candidato."""

    __tablename__ = "labels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    candidate_id: Mapped[int] = mapped_column(ForeignKey("candidate_events.id"), unique=True)
    outcome: Mapped[str] = mapped_column(String(8))  # tp | sl | timeout
    hit_ts: Mapped[int | None] = mapped_column(Integer)
    return_net: Mapped[float | None] = mapped_column(Float)
    holding_s: Mapped[int | None] = mapped_column(Integer)
    sl_gap: Mapped[float | None] = mapped_column(Float)  # perda alem do SL nominal
    computed_ms: Mapped[int] = mapped_column(Integer)
    # tb_v1 = caminho por candles de swaps (precos corrompidos, descartado)
    # tb_v2 = snapshots, barreiras 2,5%/15% (TP < custo de ida e volta)
    # tb_v3 = snapshots, barreiras 10%/10% (TP > custo de ida e volta)
    version: Mapped[str] = mapped_column(String(16), default=LABEL_VERSION,
                                         server_default="tb_v1")
