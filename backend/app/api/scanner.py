"""Status do scanner e da ingestao para o painel."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import session_scope
from ..models.token import DexSwap, Token, TokenCandle
from ..scanner.priority import compute_queue
from ..scanner.watchlist import get_watched_pairs
from ..services import settings_service as svc
from .deps import db_session

router = APIRouter(prefix="/api/scanner", tags=["scanner"])


@router.get("/status")
def scanner_status(request: Request, session: Session = Depends(db_session)) -> dict:
    queue = compute_queue(session, limit=20)
    counts = {
        "tokens": session.scalar(select(func.count(Token.id))) or 0,
        "dex_swaps": session.scalar(select(func.count(DexSwap.id))) or 0,
        "candles_1m": session.scalar(
            select(func.count(TokenCandle.id)).where(TokenCandle.timeframe == "1m")
        ) or 0,
    }
    return {
        "paused": getattr(request.app.state, "scanner_paused", False),
        "discovery": getattr(request.app.state, "discovery_stats", None),
        "market": getattr(request.app.state, "market_stats", None),
        "ingestion": getattr(request.app.state, "ingestor_stats", None),
        "counts": counts,
        "priority_queue_top20": queue,
        "settings": {
            "discovery_interval_s": svc.get_value(session, "discovery_interval_s", 60),
            "market_update_interval_s": svc.get_value(session, "market_update_interval_s", 20),
            "ingestion_enabled": svc.get_value(session, "ingestion_enabled", True),
            "ingestion_max_pairs": svc.get_value(session, "ingestion_max_pairs", 30),
        },
    }


@router.get("/watched-pairs")
def watched_pairs() -> dict:
    return {"pairs": get_watched_pairs()}
