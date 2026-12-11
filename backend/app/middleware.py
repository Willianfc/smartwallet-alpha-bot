"""Middleware de auth: metodos de escrita exigem X-API-Token."""

from __future__ import annotations

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from .config import get_settings

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
EXEMPT_PREFIXES = ("/docs", "/openapi.json", "/redoc")


class SecretAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if request.method in SAFE_METHODS:
            return await call_next(request)
        if any(request.url.path.startswith(p) for p in EXEMPT_PREFIXES):
            return await call_next(request)
        expected = get_settings().api_token or getattr(request.app.state, "api_token", None)
        if expected and request.headers.get("x-api-token") != expected:
            return JSONResponse({"detail": "Token de API invalido ou ausente"}, status_code=401)
        return await call_next(request)
