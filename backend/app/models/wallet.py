"""Modelos do dominio de smart wallets."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Wallet(Base):
    __tablename__ = "wallets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    address: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    label: Mapped[str | None] = mapped_column(String(64))
    source: Mapped[str | None] = mapped_column(String(32))  # pumpfun | bitquery | scanner | manual
    is_bot: Mapped[bool] = mapped_column(Boolean, default=False)
    bot_reason: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16), default="observed")  # observed | watch | qualified | blocked
    first_seen_ms: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)


class WalletSnapshot(Base):
    __tablename__ = "wallet_snapshots"
    __table_args__ = (Index("ix_wallet_snapshots_wallet_ts", "wallet_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    ts: Mapped[int] = mapped_column(Integer)
    metrics: Mapped[dict] = mapped_column(JSON)  # pnl, roi, winrate, pf, mdd, expectancy...


class WalletTrade(Base):
    __tablename__ = "wallet_trades"
    __table_args__ = (
        UniqueConstraint("wallet_id", "signature", "ix_index", name="uq_wtrade"),
        Index("ix_wallet_trades_wallet_ts", "wallet_id", "ts"),
        Index("ix_wallet_trades_mint_ts", "mint", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    ts: Mapped[int] = mapped_column(Integer)
    signature: Mapped[str] = mapped_column(String(96))
    ix_index: Mapped[int] = mapped_column(Integer)
    mint: Mapped[str] = mapped_column(String(64))
    side: Mapped[str] = mapped_column(String(8))  # buy | sell
    token_amount: Mapped[float | None] = mapped_column(Float)
    sol_amount: Mapped[float | None] = mapped_column(Float)
    usd_value: Mapped[float | None] = mapped_column(Float)
    fee_lamports: Mapped[int | None] = mapped_column(Integer)
    position_cycle_id: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str | None] = mapped_column(String(32))


class WalletPosition(Base):
    """Ciclo de posicao reconstruido a partir de swaps (custo medio ponderado)."""

    __tablename__ = "wallet_positions"
    __table_args__ = (Index("ix_wallet_positions_wallet_mint", "wallet_id", "mint"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    mint: Mapped[str] = mapped_column(String(64))
    opened_ms: Mapped[int] = mapped_column(Integer)
    closed_ms: Mapped[int | None] = mapped_column(Integer)
    qty_open: Mapped[float] = mapped_column(Float, default=0.0)
    cost_basis_sol: Mapped[float | None] = mapped_column(Float)
    cost_basis_known: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(16), default="open")  # open | closed | unknown
    realized_pnl_sol: Mapped[float | None] = mapped_column(Float)
    realized_pnl_usd: Mapped[float | None] = mapped_column(Float)


class WalletRanking(Base):
    __tablename__ = "wallet_rankings"
    __table_args__ = (Index("ix_wallet_rankings_scope_ts", "scope", "scope_key", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    ts: Mapped[int] = mapped_column(Integer)
    scope: Mapped[str] = mapped_column(String(24))  # overall | 7d | 30d | 90d | category | mcap | strategy | consistency | timing
    scope_key: Mapped[str | None] = mapped_column(String(32))
    rank: Mapped[int | None] = mapped_column(Integer)
    score: Mapped[float | None] = mapped_column(Float)
    metrics: Mapped[dict | None] = mapped_column(JSON)


class WalletRelationship(Base):
    __tablename__ = "wallet_relationships"
    __table_args__ = (
        UniqueConstraint("wallet_a_id", "wallet_b_id", "rel_type", name="uq_wrel"),
        Index("ix_wrel_wallets", "wallet_a_id", "wallet_b_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_a_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    wallet_b_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    rel_type: Mapped[str] = mapped_column(String(24))  # co_buy | funding | lead_lag | similar_portfolio
    score: Mapped[float | None] = mapped_column(Float)  # forca/significancia
    independence: Mapped[float | None] = mapped_column(Float)  # 1 - rho_ij
    evidence: Mapped[dict | None] = mapped_column(JSON)
    first_seen_ms: Mapped[int] = mapped_column(Integer)
    last_seen_ms: Mapped[int] = mapped_column(Integer)


class WalletCluster(Base):
    __tablename__ = "wallet_clusters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str | None] = mapped_column(String(64))
    method: Mapped[str] = mapped_column(String(32))  # connected_components | louvain | manual
    members: Mapped[dict | None] = mapped_column(JSON)  # lista de wallet_ids
    created_ms: Mapped[int] = mapped_column(Integer)
    evidence: Mapped[dict | None] = mapped_column(JSON)


class SmartWalletEvent(Base):
    __tablename__ = "smart_wallet_events"
    __table_args__ = (Index("ix_swe_mint_ts", "mint", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    mint: Mapped[str] = mapped_column(String(64))
    ts: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(16))  # buy | sell
    signature: Mapped[str | None] = mapped_column(String(96))
    token_amount: Mapped[float | None] = mapped_column(Float)
    price_usd: Mapped[float | None] = mapped_column(Float)
    weight: Mapped[float | None] = mapped_column(Float)  # W(t) no momento do match
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    detection_lag_ms: Mapped[int | None] = mapped_column(Integer)


class WalletLabel(Base):
    __tablename__ = "wallet_labels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"), index=True)
    label: Mapped[str] = mapped_column(String(32))  # bot | sniper | mev | deployer | exchange | copier | manual
    source: Mapped[str] = mapped_column(String(16), default="auto")
    evidence: Mapped[dict | None] = mapped_column(JSON)
    created_ms: Mapped[int] = mapped_column(Integer)


class WalletWatchlist(Base):
    __tablename__ = "wallet_watchlist"
    __table_args__ = (UniqueConstraint("wallet_id", name="uq_watchlist_wallet"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    added_by: Mapped[str | None] = mapped_column(String(32))
    reason: Mapped[str | None] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_ms: Mapped[int] = mapped_column(Integer)


class WalletTimingEvent(Base):
    """Compra de wallet qualificada + precos forward para medir qualidade de timing."""

    __tablename__ = "wallet_timing_events"
    __table_args__ = (Index("ix_wte_wallet_ts", "wallet_id", "buy_ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("smart_wallet_events.id"))
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"))
    mint: Mapped[str] = mapped_column(String(64))
    buy_ts: Mapped[int] = mapped_column(Integer)
    signature: Mapped[str | None] = mapped_column(String(96))
    price_at_buy: Mapped[float | None] = mapped_column(Float)
    price_before: Mapped[float | None] = mapped_column(Float)
    prices_after: Mapped[dict | None] = mapped_column(JSON)  # {"1m": p, "3m": p, ...}
    mfe: Mapped[float | None] = mapped_column(Float)  # max favorable excursion
    mae: Mapped[float | None] = mapped_column(Float)
    time_to_peak_s: Mapped[int | None] = mapped_column(Integer)
    excess_return_5m: Mapped[float | None] = mapped_column(Float)
    excess_returns: Mapped[dict | None] = mapped_column(JSON)  # {"5m": e, "30m": e, ...}
    timing_lambda: Mapped[float | None] = mapped_column(Float)  # 1.0 = entrou no fundo local
    entry_delay_ms: Mapped[int | None] = mapped_column(Integer)
    timing_vs_low_ms: Mapped[int | None] = mapped_column(Integer)
    computed: Mapped[bool] = mapped_column(Boolean, default=False)


class WalletFundingEdge(Base):
    """Transferencia de SOL entre wallets (evidencia de relacao de financiamento)."""

    __tablename__ = "wallet_funding_edges"
    __table_args__ = (UniqueConstraint("signature", name="uq_funding_sig"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    from_address: Mapped[str] = mapped_column(String(64), index=True)
    to_address: Mapped[str] = mapped_column(String(64), index=True)
    signature: Mapped[str] = mapped_column(String(96))
    ts: Mapped[int] = mapped_column(Integer)
    amount_sol: Mapped[float | None] = mapped_column(Float)
