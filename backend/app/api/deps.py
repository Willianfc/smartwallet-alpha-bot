"""Dependencias compartilhadas: autenticacao e sessao de banco."""

from __future__ import annotations

from fastapi import Depends, Header, HTTPException, Request, WebSocket
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_session


def db_session() -> Session:
    session = get_session()
    try:
        yield session
    finally:
        session.close()


def require_auth(
    request: Request,
    x_api_token: str | None = Header(default=None),
) -> None:
    """Autenticacao por token local para endpoints de escrita.

    Se API_TOKEN nao estiver configurada, o app usa um token efemero
    (app.state.api_token) mostrado no log de boot.
    """
    expected = get_settings().api_token or getattr(request.app.state, "api_token", None)
    if not expected:
        return
    if x_api_token != expected:
        raise HTTPException(status_code=401, detail="Token de API invalido ou ausente")


async def ws_auth(websocket: WebSocket) -> bool:
    expected = get_settings().api_token or getattr(websocket.app.state, "api_token", None)
    if not expected:
        return True
    return websocket.query_params.get("token") == expected


DbSession = Depends(db_session)
Auth = Depends(require_auth)
