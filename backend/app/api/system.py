"""Operacoes de sistema: backup, estado do bot, overview do portfolio."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models.execution import Position, Trade
from ..models.system import Alert, SystemLog
from ..models.wallet import Wallet
from ..models.token import Token
from ..services import backup as backup_service
from ..services import settings_service as svc
from .deps import db_session, require_auth

router = APIRouter(prefix="/api", tags=["system"])


@router.post("/system/backup", dependencies=[Depends(require_auth)])
def create_backup() -> dict:
    path = backup_service.create_backup()
    ok = backup_service.verify_backup(path)
    return {"backup": str(path), "integrity_ok": ok}


class BotStateUpdate(BaseModel):
    scanner_paused: bool | None = None


@router.get("/bot/state")
def bot_state(request: Request, session: Session = Depends(db_session)) -> dict:
    return {
        "scanner_paused": getattr(request.app.state, "scanner_paused", False),
        "execution_mode": svc.get_value(session, "execution_mode", "paper"),
        "real_armed": getattr(request.app.state, "real_armed", False),
    }


@router.post("/bot/state", dependencies=[Depends(require_auth)])
def set_bot_state(body: BotStateUpdate, request: Request) -> dict:
    if body.scanner_paused is not None:
        request.app.state.scanner_paused = body.scanner_paused
    return {"scanner_paused": request.app.state.scanner_paused}


@router.get("/overview")
def overview(request: Request, session: Session = Depends(db_session)) -> dict:
    """Metricas reais do banco. Zeros/null = sem dados ainda (nao inventados)."""
    open_positions = session.scalar(
        select(func.count(Position.id)).where(Position.state == "open")
    ) or 0
    total_trades = session.scalar(select(func.count(Trade.id))) or 0
    realized = session.scalar(
        select(func.coalesce(func.sum(Position.realized_pnl_usd), 0.0))
        .where(Position.state == "closed")
    )
    open_mints = session.scalars(
        select(Position.mint).where(Position.state == "open")
    ).all()

    wins = session.scalar(
        select(func.count(Position.id)).where(
            Position.state == "closed", Position.realized_pnl_usd > 0
        )
    ) or 0
    losses = session.scalar(
        select(func.count(Position.id)).where(
            Position.state == "closed", Position.realized_pnl_usd <= 0
        )
    ) or 0

    return {
        "capital_authorized_usd": svc.get_value(session, "capital_authorized_usd", 20.0),
        "position_size_usd": svc.get_value(session, "position_size_usd", 2.0),
        "execution_mode": svc.get_value(session, "execution_mode", "paper"),
        "real_armed": getattr(request.app.state, "real_armed", False),
        "scanner_paused": getattr(request.app.state, "scanner_paused", False),
        "open_positions": open_positions,
        "open_mints": open_mints,
        "total_trades": total_trades,
        "closed_trades": wins + losses,
        "wins": wins,
        "losses": losses,
        "win_rate": (wins / (wins + losses)) if (wins + losses) else None,
        "realized_pnl_usd": realized,
        "unrealized_pnl_usd": None,  # calculado quando houver posicoes e precos
        "tokens_tracked": session.scalar(select(func.count(Token.id))) or 0,
        "wallets_tracked": session.scalar(select(func.count(Wallet.id))) or 0,
        "open_alerts": session.scalar(
            select(func.count(Alert.id)).where(Alert.acked == False)  # noqa: E712
        ) or 0,
        "log_lines": session.scalar(select(func.count(SystemLog.id))) or 0,
    }
