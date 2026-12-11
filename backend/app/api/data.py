"""Endpoints de dados para as telas do painel (FASE 1: consultas reais,
retornam vazio quando nao ha dados - nunca dados falsos)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..models.execution import Order, Position, Trade
from ..models.signal import Match
from ..models.token import Token, TokenSnapshot
from .deps import db_session

router = APIRouter(prefix="/api", tags=["data"])


@router.get("/tokens")
def tokens(limit: int = Query(default=100, le=500), session: Session = Depends(db_session)) -> dict:
    tokens_list = session.scalars(
        select(Token).order_by(desc(Token.first_seen_ms)).limit(limit)
    ).all()
    # Ultimo snapshot por token (preco/liquidez/volume atuais)
    from sqlalchemy import func
    latest = {}
    if tokens_list:
        max_ts = dict(session.execute(
            select(TokenSnapshot.token_id, func.max(TokenSnapshot.ts))
            .where(TokenSnapshot.token_id.in_([t.id for t in tokens_list]))
            .group_by(TokenSnapshot.token_id)
        ).all())
        for s in session.scalars(
            select(TokenSnapshot).where(TokenSnapshot.token_id.in_(max_ts.keys()))
        ).all():
            if max_ts.get(s.token_id) == s.ts and s.token_id not in latest:
                latest[s.token_id] = s
    return {"items": [
        {"mint": t.mint, "symbol": t.symbol, "name": t.name, "origin": t.origin,
         "status": t.status, "first_seen_ms": t.first_seen_ms,
         "price_usd": (s := latest.get(t.id)) and s.price_usd,
         "liquidity_usd": s and s.liquidity_usd,
         "volume_m5": s and s.volume_m5, "mcap_usd": s and s.mcap_usd,
         "buys_m5": s and s.buys_m5, "sells_m5": s and s.sells_m5}
        for t in tokens_list
    ]}


@router.get("/matches")
def matches(limit: int = Query(default=50, le=200), session: Session = Depends(db_session)) -> dict:
    rows = session.scalars(select(Match).order_by(desc(Match.ts)).limit(limit)).all()
    return {"items": [
        {"id": m.id, "mint": m.mint, "ts": m.ts, "state": m.state,
         "coin_score": m.coin_score, "trader_score_avg": m.trader_score_avg,
         "n_eff": m.n_eff, "signal_score": m.signal_score,
         "p_tp": m.p_tp, "ev_net_usd": m.ev_net_usd, "reasons": m.reasons}
        for m in rows
    ]}


@router.get("/signals")
def signals(limit: int = Query(default=100, le=500), session: Session = Depends(db_session)) -> dict:
    from ..models.signal import Signal, SignalReason
    rows = session.scalars(select(Signal).order_by(desc(Signal.ts)).limit(limit)).all()
    reasons = {}
    if rows:
        for r in session.scalars(
            select(SignalReason).where(SignalReason.subject_type == "signal")
            .where(SignalReason.subject_id.in_([s.id for s in rows]))
        ).all():
            reasons.setdefault(r.subject_id, []).append(r.code)
    return {"items": [
        {"id": s.id, "match_id": s.match_id, "ts": s.ts, "action": s.action,
         "state": s.state, "reasons": s.reasons, "codes": reasons.get(s.id, [])}
        for s in rows]}


@router.get("/positions")
def positions(session: Session = Depends(db_session)) -> dict:
    rows = session.scalars(
        select(Position).where(Position.state == "open").order_by(desc(Position.opened_ms))
    ).all()
    return {"items": [
        {"id": p.id, "mode": p.mode, "mint": p.mint, "opened_ms": p.opened_ms,
         "qty_open": p.qty_open, "cost_usd": p.cost_usd,
         "tp_price_usd": p.tp_price_usd, "sl_price_usd": p.sl_price_usd,
         "state": p.state}
        for p in rows
    ]}


@router.get("/trades")
def trades(limit: int = Query(default=100, le=500), session: Session = Depends(db_session)) -> dict:
    rows = session.scalars(select(Trade).order_by(desc(Trade.ts)).limit(limit)).all()
    return {"items": [
        {"id": t.id, "ts": t.ts, "mode": t.mode, "side": t.side, "mint": t.mint,
         "qty": t.qty, "price_usd": t.price_usd, "usd_amount": t.usd_amount,
         "signature": t.signature, "reasons": t.reasons}
        for t in rows
    ]}


@router.get("/orders")
def orders(limit: int = Query(default=100, le=500), session: Session = Depends(db_session)) -> dict:
    rows = session.scalars(select(Order).order_by(desc(Order.created_ms)).limit(limit)).all()
    return {"items": [
        {"id": o.id, "mode": o.mode, "side": o.side, "mint": o.mint,
         "state": o.state, "amount_in_usd": o.amount_in_usd, "error": o.error}
        for o in rows
    ]}


@router.get("/quant/summary")
def quant_summary(session: Session = Depends(db_session)) -> dict:
    """Resumo do Quant Lab. Vazio ate haver trades rotulados e modelos."""
    from ..models.ml import BacktestRun, ModelVersion

    models = session.scalars(select(ModelVersion).order_by(desc(ModelVersion.created_ms))).all()
    backtests = session.scalars(select(BacktestRun).order_by(desc(BacktestRun.ts)).limit(20)).all()
    return {
        "has_data": False,
        "models": [{"id": m.id, "name": m.name, "algorithm": m.algorithm,
                    "status": m.status, "metrics": m.metrics} for m in models],
        "backtests": [{"id": b.id, "ts": b.ts, "status": b.status,
                       "metrics": b.metrics} for b in backtests],
        "note": "Sem dados rotulados ainda. O Quant Lab ganha vida apos o paper trading acumular resultados.",
    }
