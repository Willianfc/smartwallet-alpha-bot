"""Modelos do dominio de tokens e dados de mercado."""

from __future__ import annotations

from sqlalchemy import JSON, Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


class Token(Base):
    __tablename__ = "tokens"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mint: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    symbol: Mapped[str | None] = mapped_column(String(32))
    name: Mapped[str | None] = mapped_column(String(128))
    decimals: Mapped[int | None] = mapped_column(Integer)
    program: Mapped[str | None] = mapped_column(String(64))  # spl-token | token-2022
    deployer_id: Mapped[int | None] = mapped_column(ForeignKey("deployers.id"))
    origin: Mapped[str | None] = mapped_column(String(32))  # pumpfun_curve | pumpswap | raydium | ...
    chain_created_ms: Mapped[int | None] = mapped_column(Integer)  # block_time de criacao
    first_seen_ms: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default="active")  # active | watch | blocked | dead
    tags: Mapped[dict | None] = mapped_column(JSON)


class Deployer(Base):
    __tablename__ = "deployers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    address: Mapped[str] = mapped_column(String(64), unique=True)
    first_seen_ms: Mapped[int] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)


class TokenPair(Base):
    __tablename__ = "token_pairs"
    __table_args__ = (UniqueConstraint("dex", "pair_address", name="uq_pair_dex_addr"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"), index=True)
    dex: Mapped[str] = mapped_column(String(32))  # pumpswap | raydium | orca | meteora | pumpfun_curve
    pair_address: Mapped[str] = mapped_column(String(64))
    quote_mint: Mapped[str | None] = mapped_column(String(64))
    liquidity_usd: Mapped[float | None] = mapped_column(Float)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    first_seen_ms: Mapped[int] = mapped_column(Integer)
    last_seen_ms: Mapped[int] = mapped_column(Integer)


class TokenSnapshot(Base):
    __tablename__ = "token_snapshots"
    __table_args__ = (Index("ix_token_snapshots_token_ts", "token_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"))
    ts: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32))  # dexscreener | onchain | geckoterminal
    price_usd: Mapped[float | None] = mapped_column(Float)
    price_sol: Mapped[float | None] = mapped_column(Float)
    liquidity_usd: Mapped[float | None] = mapped_column(Float)
    mcap_usd: Mapped[float | None] = mapped_column(Float)
    fdv_usd: Mapped[float | None] = mapped_column(Float)
    volume_m5: Mapped[float | None] = mapped_column(Float)
    volume_h1: Mapped[float | None] = mapped_column(Float)
    volume_h6: Mapped[float | None] = mapped_column(Float)
    volume_h24: Mapped[float | None] = mapped_column(Float)
    buys_m5: Mapped[int | None] = mapped_column(Integer)
    sells_m5: Mapped[int | None] = mapped_column(Integer)
    buyers_m5: Mapped[int | None] = mapped_column(Integer)
    sellers_m5: Mapped[int | None] = mapped_column(Integer)
    raw: Mapped[dict | None] = mapped_column(JSON)


class TokenCandle(Base):
    __tablename__ = "token_candles"
    __table_args__ = (
        UniqueConstraint("token_id", "timeframe", "ts", name="uq_candle"),
        Index("ix_token_candles_token_tf_ts", "token_id", "timeframe", "ts"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"))
    timeframe: Mapped[str] = mapped_column(String(8))  # 1m | 5m | 15m
    ts: Mapped[int] = mapped_column(Integer)  # open time
    open: Mapped[float] = mapped_column(Float)
    high: Mapped[float] = mapped_column(Float)
    low: Mapped[float] = mapped_column(Float)
    close: Mapped[float] = mapped_column(Float)
    volume_usd: Mapped[float | None] = mapped_column(Float)
    trades: Mapped[int | None] = mapped_column(Integer)
    buys: Mapped[int | None] = mapped_column(Integer)
    sells: Mapped[int | None] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32), default="swaps")


class TokenFeature(Base):
    __tablename__ = "token_features"
    __table_args__ = (Index("ix_token_features_token_ts", "token_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"))
    ts: Mapped[int] = mapped_column(Integer)
    feature_version: Mapped[str] = mapped_column(String(32))
    payload: Mapped[dict] = mapped_column(JSON)


class DexSwap(Base):
    """Trade granular on-chain. Fonte de candles, labels, wash trading e timing."""

    __tablename__ = "dex_swaps"
    __table_args__ = (
        UniqueConstraint("signature", "ix_index", name="uq_swap_sig_ix"),
        Index("ix_dex_swaps_mint_ts", "mint", "block_time_ms"),
        Index("ix_dex_swaps_wallet_ts", "wallet", "block_time_ms"),
        Index("ix_dex_swaps_time", "block_time_ms"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    signature: Mapped[str] = mapped_column(String(96))
    ix_index: Mapped[int] = mapped_column(Integer)
    slot: Mapped[int | None] = mapped_column(Integer)
    block_time_ms: Mapped[int] = mapped_column(Integer)
    program: Mapped[str | None] = mapped_column(String(64))
    dex: Mapped[str | None] = mapped_column(String(32))
    pair_address: Mapped[str | None] = mapped_column(String(64))
    mint: Mapped[str] = mapped_column(String(64))
    token_amount: Mapped[float | None] = mapped_column(Float)  # unidades UI (+ compra / - venda)
    token_amount_raw: Mapped[str | None] = mapped_column(String(40))
    quote_amount_sol: Mapped[float | None] = mapped_column(Float)
    usd_value: Mapped[float | None] = mapped_column(Float)
    side: Mapped[str | None] = mapped_column(String(8))  # buy | sell (perspectiva da wallet)
    wallet: Mapped[str | None] = mapped_column(String(64))


class TokenSecurityCheck(Base):
    __tablename__ = "token_security_checks"
    __table_args__ = (Index("ix_tsc_token_ts", "token_id", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token_id: Mapped[int] = mapped_column(ForeignKey("tokens.id"))
    ts: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(32))  # internal | rugcheck | helius
    check_name: Mapped[str] = mapped_column(String(64))
    passed: Mapped[bool | None] = mapped_column(Boolean)  # None = desconhecido
    severity: Mapped[str | None] = mapped_column(String(16))  # info | warn | veto
    details: Mapped[dict | None] = mapped_column(JSON)


class TokenBlacklist(Base):
    __tablename__ = "token_blacklist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mint: Mapped[str] = mapped_column(String(64), unique=True)
    reason: Mapped[str | None] = mapped_column(Text)
    created_ms: Mapped[int] = mapped_column(Integer)


class DeployerBlacklist(Base):
    __tablename__ = "deployer_blacklist"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    address: Mapped[str] = mapped_column(String(64), unique=True)
    reason: Mapped[str | None] = mapped_column(Text)
    created_ms: Mapped[int] = mapped_column(Integer)


class Regime(Base):
    __tablename__ = "regimes"
    __table_args__ = (Index("ix_regimes_ts", "ts"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[int] = mapped_column(Integer)
    regime: Mapped[str] = mapped_column(String(16))  # low | normal | high
    metrics: Mapped[dict | None] = mapped_column(JSON)
