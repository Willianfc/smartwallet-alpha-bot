"""Modelos de execucao: ordens, transacoes, posicoes, trades, portfolio."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base

# State machine das ordens:
# CREATED -> QUOTED -> SIGNED -> SUBMITTED -> CONFIRMED -> SETTLED
#                                                \-> FAILED | EXPIRED | UNKNOWN
ORDER_STATES = {
    "created", "quoted", "signed", "submitted",
    "confirmed", "settled", "failed", "expired", "unknown",
}


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (Index("ix_orders_state_ts", "state", "created_ms"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), unique=True)
    created_ms: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(8))  # paper | real
    side: Mapped[str] = mapped_column(String(8))  # buy | sell
    mint: Mapped[str] = mapped_column(String(64))
    amount_in_lamports: Mapped[int | None] = mapped_column(Integer)
    amount_in_usd: Mapped[float | None] = mapped_column(Float)
    state: Mapped[str] = mapped_column(String(16), default="created")
    signal_id: Mapped[int | None] = mapped_column(ForeignKey("signals.id"))
    slippage_bps: Mapped[int | None] = mapped_column(Integer)
    quote: Mapped[dict | None] = mapped_column(JSON)  # cotacao Jupiter (nunca = execucao)
    error: Mapped[str | None] = mapped_column(String(512))


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (Index("ix_transactions_sig", "signature"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    signature: Mapped[str | None] = mapped_column(String(96))
    slot: Mapped[int | None] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(16), default="submitted")  # submitted | confirmed | finalized | failed | expired | unknown
    sent_ms: Mapped[int | None] = mapped_column(Integer)
    confirmed_ms: Mapped[int | None] = mapped_column(Integer)
    last_valid_block_height: Mapped[int | None] = mapped_column(Integer)
    fee_lamports: Mapped[int | None] = mapped_column(Integer)
    priority_fee_lamports: Mapped[int | None] = mapped_column(Integer)
    pre_balances: Mapped[dict | None] = mapped_column(JSON)
    post_balances: Mapped[dict | None] = mapped_column(JSON)
    raw_error: Mapped[str | None] = mapped_column(String(1024))


class Position(Base):
    __tablename__ = "positions"
    __table_args__ = (Index("ix_positions_state", "state"), Index("ix_positions_mint_state", "mint", "state"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(8))  # paper | real
    mint: Mapped[str] = mapped_column(String(64))
    ata_address: Mapped[str | None] = mapped_column(String(64))
    opened_ms: Mapped[int] = mapped_column(Integer)
    closed_ms: Mapped[int | None] = mapped_column(Integer)
    qty_open: Mapped[float] = mapped_column(Float)
    qty_received_raw: Mapped[str | None] = mapped_column(String(40))
    cost_sol: Mapped[float | None] = mapped_column(Float)
    cost_usd: Mapped[float | None] = mapped_column(Float)
    avg_entry_price_usd: Mapped[float | None] = mapped_column(Float)
    tp_price_usd: Mapped[float | None] = mapped_column(Float)
    sl_price_usd: Mapped[float | None] = mapped_column(Float)
    state: Mapped[str] = mapped_column(String(16), default="open")  # open | closing | closed | blocked
    close_reason: Mapped[str | None] = mapped_column(String(32))  # tp | sl | trailing | time | liquidity | risk | manual
    realized_pnl_sol: Mapped[float | None] = mapped_column(Float)
    realized_pnl_usd: Mapped[float | None] = mapped_column(Float)


class Trade(Base):
    __tablename__ = "trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    position_id: Mapped[int | None] = mapped_column(ForeignKey("positions.id"))
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"))
    ts: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(8))
    side: Mapped[str] = mapped_column(String(8))
    mint: Mapped[str] = mapped_column(String(64))
    qty: Mapped[float | None] = mapped_column(Float)
    price_usd: Mapped[float | None] = mapped_column(Float)
    sol_amount: Mapped[float | None] = mapped_column(Float)
    usd_amount: Mapped[float | None] = mapped_column(Float)
    fees_lamports: Mapped[int | None] = mapped_column(Integer)
    signature: Mapped[str | None] = mapped_column(String(96))
    reasons: Mapped[dict | None] = mapped_column(JSON)


class PortfolioSnapshot(Base):
    __tablename__ = "portfolio_snapshots"
    __table_args__ = (Index("ix_portfolio_snapshots_ts", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[int] = mapped_column(Integer)
    mode: Mapped[str] = mapped_column(String(8))
    sol_balance: Mapped[float | None] = mapped_column(Float)
    total_usd: Mapped[float | None] = mapped_column(Float)
    available_usd: Mapped[float | None] = mapped_column(Float)
    invested_usd: Mapped[float | None] = mapped_column(Float)
    reserved_usd: Mapped[float | None] = mapped_column(Float)  # fees + rents
    unrealized_usd: Mapped[float | None] = mapped_column(Float)
    realized_cum_usd: Mapped[float | None] = mapped_column(Float)
    metrics: Mapped[dict | None] = mapped_column(JSON)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    key: Mapped[str] = mapped_column(String(64), unique=True)
    scope: Mapped[str] = mapped_column(String(32))
    subject_id: Mapped[int | None] = mapped_column(Integer)
    created_ms: Mapped[int] = mapped_column(Integer)
    result: Mapped[dict | None] = mapped_column(JSON)
