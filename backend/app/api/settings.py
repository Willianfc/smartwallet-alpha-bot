"""Settings nao-secretas + status de segredos + arming de execucao real."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..config import get_settings as get_app_settings
from ..database import write_lock
from ..services import settings_service as svc
from .deps import db_session, require_auth

router = APIRouter(prefix="/api", tags=["settings"])


class SettingUpdate(BaseModel):
    value: object


class ArmRequest(BaseModel):
    confirm_phrase: str


ARM_PHRASE = "ARMAR EXECUCAO REAL"


@router.get("/settings")
def read_settings(request: Request, session: Session = Depends(db_session)) -> dict:
    app_cfg = get_app_settings()
    return {
        "settings": svc.get_all(session),
        "secrets_configured": svc.secret_status(app_cfg),
        "execution_mode": svc.get_value(session, "execution_mode", "paper"),
        "real_trading": {
            "env_enabled": app_cfg.enable_real_trading,
            "armed": getattr(request.app.state, "real_armed", False),
            "keypair_configured": bool(app_cfg.solana_keypair_path),
        },
    }


@router.put("/settings/{key}", dependencies=[Depends(require_auth)])
def update_setting(key: str, body: SettingUpdate, session: Session = Depends(db_session)) -> dict:
    try:
        with write_lock():
            row = svc.set_value(session, key, body.value, actor="ui")
            session.commit()
    except KeyError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"key": row.key, "value": body.value}


@router.post("/execution/arm", dependencies=[Depends(require_auth)])
def arm_real_trading(body: ArmRequest, request: Request, session: Session = Depends(db_session)) -> dict:
    """Arma execucao real. Desarma automaticamente a cada reinicio.

    Requisitos (plano.md): env ENABLE_REAL_TRADING, keypair configurada,
    modo 'real' nas settings, frase de confirmacao e auth.
    """
    s = get_app_settings()
    if body.confirm_phrase != ARM_PHRASE:
        raise HTTPException(400, f"Frase de confirmacao incorreta. Digite: {ARM_PHRASE}")
    if not s.enable_real_trading:
        raise HTTPException(403, "ENABLE_REAL_TRADING nao esta true no ambiente")
    if not s.solana_keypair_path:
        raise HTTPException(403, "SOLANA_KEYPAIR_PATH nao configurada")
    if svc.get_value(session, "execution_mode", "paper") != "real":
        raise HTTPException(403, "execution_mode != 'real' nas settings")
    request.app.state.real_armed = True
    return {"armed": True}


@router.post("/execution/disarm", dependencies=[Depends(require_auth)])
def disarm_real_trading(request: Request) -> dict:
    request.app.state.real_armed = False
    return {"armed": False}
