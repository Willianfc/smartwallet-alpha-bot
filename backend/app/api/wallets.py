"""Endpoints do Wallet Engine (FASE 3): lista, ranking, detalhe, timing,
clusters, watchlist e execucao manual do ciclo."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from ..core.time import now_ms
from ..database import write_lock
from ..models.wallet import (
    SmartWalletEvent, Wallet, WalletCluster, WalletLabel, WalletPosition,
    WalletRanking, WalletRelationship, WalletSnapshot, WalletTimingEvent,
    WalletTrade, WalletWatchlist,
)
from .deps import db_session, require_auth

router = APIRouter(prefix="/api/wallets", tags=["wallets"])


def _latest_metrics(session: Session, wallet_ids: list[int]) -> dict[int, dict]:
    if not wallet_ids:
        return {}
    sub = (select(WalletSnapshot.wallet_id, func.max(WalletSnapshot.ts).label("ts"))
           .where(WalletSnapshot.wallet_id.in_(wallet_ids))
           .group_by(WalletSnapshot.wallet_id).subquery())
    rows = session.execute(
        select(WalletSnapshot.wallet_id, WalletSnapshot.metrics)
        .join(sub, (WalletSnapshot.wallet_id == sub.c.wallet_id)
              & (WalletSnapshot.ts == sub.c.ts))
    ).all()
    return {wid: m for wid, m in rows}


def _latest_ranks(session: Session, wallet_ids: list[int]) -> dict[int, dict]:
    if not wallet_ids:
        return {}
    sub = (select(WalletRanking.wallet_id, func.max(WalletRanking.ts).label("ts"))
           .where(WalletRanking.wallet_id.in_(wallet_ids))
           .where(WalletRanking.scope == "overall")
           .group_by(WalletRanking.wallet_id).subquery())
    rows = session.execute(
        select(WalletRanking.wallet_id, WalletRanking.rank, WalletRanking.score)
        .join(sub, (WalletRanking.wallet_id == sub.c.wallet_id)
              & (WalletRanking.ts == sub.c.ts))
    ).all()
    return {wid: {"rank": r, "score": s} for wid, r, s in rows}


@router.get("")
def list_wallets(
    status: str | None = None,
    min_score: float | None = None,
    limit: int = Query(default=100, le=500),
    session: Session = Depends(db_session),
) -> dict:
    q = select(Wallet).order_by(desc(Wallet.first_seen_ms)).limit(limit)
    if status:
        q = q.where(Wallet.status == status)
    wallets = session.scalars(q).all()
    metrics = _latest_metrics(session, [w.id for w in wallets])
    ranks = _latest_ranks(session, [w.id for w in wallets])
    items = []
    for w in wallets:
        sc = (ranks.get(w.id) or {}).get("score")
        if min_score is not None and (sc is None or sc < min_score):
            continue
        items.append({
            "id": w.id, "address": w.address, "label": w.label,
            "source": w.source, "is_bot": w.is_bot, "bot_reason": w.bot_reason,
            "status": w.status, "first_seen_ms": w.first_seen_ms,
            "rank": (ranks.get(w.id) or {}).get("rank"), "score": sc,
            "metrics": metrics.get(w.id),
        })
    return {"items": items, "total": len(items)}


@router.get("/ranking")
def ranking(scope: str = "overall", limit: int = Query(default=100, le=500),
            session: Session = Depends(db_session)) -> dict:
    sub = (select(WalletRanking.wallet_id, func.max(WalletRanking.ts).label("ts"))
           .where(WalletRanking.scope == scope)
           .group_by(WalletRanking.wallet_id).subquery())
    rows = session.execute(
        select(WalletRanking, Wallet.address, Wallet.status)
        .join(sub, (WalletRanking.wallet_id == sub.c.wallet_id)
              & (WalletRanking.ts == sub.c.ts))
        .join(Wallet, Wallet.id == WalletRanking.wallet_id)
        .order_by(WalletRanking.score.desc())
        .limit(limit)
    ).all()
    return {"scope": scope, "items": [
        {"wallet": addr, "status": st, "score": r.score, "rank": r.rank,
         "ts": r.ts, "metrics": r.metrics} for r, addr, st in rows]}


@router.get("/clusters")
def clusters(session: Session = Depends(db_session)) -> dict:
    latest = session.scalars(
        select(WalletCluster).order_by(desc(WalletCluster.id)).limit(50)).all()
    return {"items": [
        {"id": c.id, "method": c.method, "members": c.members,
         "created_ms": c.created_ms, "evidence": c.evidence}
        for c in latest]}


@router.get("/{address}")
def wallet_detail(address: str, session: Session = Depends(db_session)) -> dict:
    w = session.scalar(select(Wallet).where(Wallet.address == address))
    if not w:
        raise HTTPException(404, "Wallet desconhecida")

    metrics = _latest_metrics(session, [w.id]).get(w.id)
    rank = _latest_ranks(session, [w.id]).get(w.id)
    labels = session.scalars(
        select(WalletLabel).where(WalletLabel.wallet_id == w.id)).all()
    positions = session.scalars(
        select(WalletPosition).where(WalletPosition.wallet_id == w.id)
        .order_by(desc(WalletPosition.opened_ms)).limit(100)).all()
    trades = session.scalars(
        select(WalletTrade).where(WalletTrade.wallet_id == w.id)
        .order_by(desc(WalletTrade.ts)).limit(100)).all()
    timing = session.scalars(
        select(WalletTimingEvent).where(WalletTimingEvent.wallet_id == w.id)
        .order_by(desc(WalletTimingEvent.buy_ts)).limit(50)).all()
    rels = session.scalars(
        select(WalletRelationship).where(
            (WalletRelationship.wallet_a_id == w.id)
            | (WalletRelationship.wallet_b_id == w.id))).all()
    events = session.scalars(
        select(SmartWalletEvent).where(SmartWalletEvent.wallet_id == w.id)
        .order_by(desc(SmartWalletEvent.ts)).limit(50)).all()

    return {
        "wallet": {"id": w.id, "address": w.address, "label": w.label,
                   "source": w.source, "is_bot": w.is_bot,
                   "bot_reason": w.bot_reason, "status": w.status,
                   "first_seen_ms": w.first_seen_ms},
        "metrics": metrics, "rank": rank,
        "labels": [{"label": l.label, "source": l.source,
                    "evidence": l.evidence} for l in labels],
        "positions": [
            {"mint": p.mint, "status": p.status, "opened_ms": p.opened_ms,
             "closed_ms": p.closed_ms, "qty_open": p.qty_open,
             "cost_basis_sol": p.cost_basis_sol,
             "cost_basis_known": p.cost_basis_known,
             "realized_pnl_sol": p.realized_pnl_sol}
            for p in positions],
        "trades": [
            {"ts": t.ts, "signature": t.signature, "mint": t.mint,
             "side": t.side, "token_amount": t.token_amount,
             "sol_amount": t.sol_amount, "usd_value": t.usd_value}
            for t in trades],
        "timing": [
            {"mint": t.mint, "buy_ts": t.buy_ts, "price_at_buy": t.price_at_buy,
             "price_before": t.price_before, "mfe": t.mfe, "mae": t.mae,
             "timing_lambda": t.timing_lambda,
             "excess_returns": t.excess_returns,
             "entry_delay_ms": t.entry_delay_ms,
             "timing_vs_low_ms": t.timing_vs_low_ms}
            for t in timing],
        "relationships": [
            {"a": r.wallet_a_id, "b": r.wallet_b_id, "type": r.rel_type,
             "score": r.score, "independence": r.independence,
             "evidence": r.evidence} for r in rels],
        "events": [
            {"ts": e.ts, "mint": e.mint, "type": e.event_type,
             "signature": e.signature,
             "detection_lag_ms": e.detection_lag_ms}
            for e in events],
    }


@router.post("/{address}/watch")
def watch_wallet(address: str, reason: str | None = None,
                 session: Session = Depends(db_session),
                 _=Depends(require_auth)) -> dict:
    w = session.scalar(select(Wallet).where(Wallet.address == address))
    if not w:
        raise HTTPException(404, "Wallet desconhecida")
    with write_lock():
        if w.status == "observed":
            w.status = "watch"
        wl = session.scalar(select(WalletWatchlist).where(
            WalletWatchlist.wallet_id == w.id))
        if wl:
            wl.active = True
            if reason:
                wl.reason = reason
        else:
            session.add(WalletWatchlist(
                wallet_id=w.id, added_by="api", reason=reason,
                active=True, created_ms=now_ms()))
        session.commit()
    return {"ok": True, "status": w.status}


@router.post("/{address}/block")
def block_wallet(address: str, session: Session = Depends(db_session),
                 _=Depends(require_auth)) -> dict:
    w = session.scalar(select(Wallet).where(Wallet.address == address))
    if not w:
        raise HTTPException(404, "Wallet desconhecida")
    with write_lock():
        w.status = "blocked"
        session.commit()
    return {"ok": True, "status": "blocked"}


@router.post("/engine/run")
async def run_engine(_=Depends(require_auth)) -> dict:
    """Dispara um ciclo do Wallet Engine manualmente (dev/diagnostico)."""
    from ..wallet_engine.engine import wallet_engine_cycle
    return await wallet_engine_cycle(rpc=None)
