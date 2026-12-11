"""Risk Engine: gates pre-trade (plano.md G7, B.7).

Cada veto gera RiskEvent persistido + codigo no SignalReason.
Gates:
- max_open_positions, max_trades_per_day
- perda realizada diaria / semanal
- perdas consecutivas -> pausa
- drawdown do portfolio vs capital autorizado
- dados stale (snapshot do token > staleness_ms)
- trading_enabled (kill switch manual)
"""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.time import now_ms
from ..models.execution import Position, Trade
from ..models.system import RiskEvent
from ..services import settings_service as svc

DAY = 86_400_000


def _day_start(now: int) -> int:
    return now - (now % DAY)


def _record(session: Session, code: str, severity: str, detail: dict) -> None:
    session.add(RiskEvent(ts=now_ms(), code=code, severity=severity,
                          detail=detail))


def check_entry(session: Session, mint: str, snapshot_age_ms: int | None,
                mode: str = "paper") -> list[str]:
    """Retorna lista de codigos de veto (vazia = liberado)."""
    now = now_ms()
    vetoes: list[str] = []

    if not svc.get_value(session, "trading_enabled", True):
        vetoes.append("trading_disabled")

    if mode == "paper" and not svc.get_value(session, "paper_trading_enabled", True):
        vetoes.append("paper_trading_disabled")

    open_pos = session.scalar(
        select(func.count(Position.id)).where(Position.state == "open")) or 0
    max_open = svc.get_value(session, "max_open_positions", 2)
    if open_pos >= max_open:
        vetoes.append("max_open_positions")

    day0 = _day_start(now)
    trades_today = session.scalar(
        select(func.count(Trade.id))
        .where(Trade.ts >= day0).where(Trade.side == "buy")) or 0
    if trades_today >= svc.get_value(session, "max_trades_per_day", 10):
        vetoes.append("max_trades_per_day")

    pnl_today = session.scalar(
        select(func.coalesce(func.sum(Position.realized_pnl_usd), 0.0))
        .where(Position.closed_ms >= day0).where(Position.state == "closed")) or 0.0
    if pnl_today <= -abs(svc.get_value(session, "max_daily_loss_usd", 2.0)):
        vetoes.append("max_daily_loss")

    pnl_week = session.scalar(
        select(func.coalesce(func.sum(Position.realized_pnl_usd), 0.0))
        .where(Position.closed_ms >= now - 7 * DAY)
        .where(Position.state == "closed")) or 0.0
    if pnl_week <= -abs(svc.get_value(session, "max_weekly_loss_usd", 5.0)):
        vetoes.append("max_weekly_loss")

    recent = session.scalars(
        select(Position.realized_pnl_usd)
        .where(Position.state == "closed")
        .order_by(Position.closed_ms.desc()).limit(10)).all()
    consec = 0
    for p in recent:
        if p is not None and p < 0:
            consec += 1
        else:
            break
    if consec >= svc.get_value(session, "max_consecutive_losses", 3):
        vetoes.append("consecutive_losses")

    total_pnl = session.scalar(
        select(func.coalesce(func.sum(Position.realized_pnl_usd), 0.0))
        .where(Position.state == "closed")) or 0.0
    capital = svc.get_value(session, "capital_authorized_usd", 20.0)
    if capital > 0 and -total_pnl / capital >= \
            svc.get_value(session, "max_drawdown_pct", 25.0) / 100.0:
        vetoes.append("max_drawdown")

    stale_ms = svc.get_value(session, "market_data_stale_ms", 120_000)
    if snapshot_age_ms is not None and snapshot_age_ms > stale_ms:
        vetoes.append("stale_market_data")

    for code in vetoes:
        _record(session, code, "veto", {"mint": mint, "mode": mode})
    return vetoes
