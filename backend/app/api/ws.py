"""WebSocket /api/ws/events - eventos em tempo real para o painel."""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from ..core.time import now_ms
from .deps import ws_auth

logger = logging.getLogger(__name__)
router = APIRouter()


class EventBus:
    """Broadcast in-process de eventos para clientes do painel."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._clients.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def publish(self, event_type: str, payload: dict) -> None:
        if not self._clients:
            return
        msg = json.dumps({"type": event_type, "ts": now_ms(), "data": payload})
        dead = []
        for ws in self._clients:
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)


bus = EventBus()


@router.websocket("/api/ws/events")
async def events_ws(websocket: WebSocket) -> None:
    if not await ws_auth(websocket):
        await websocket.close(code=4401)
        return
    await bus.connect(websocket)
    try:
        await websocket.send_text(json.dumps({"type": "hello", "ts": now_ms()}))
        while True:
            # Mantem a conexao viva; recebe pings do cliente.
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        bus.disconnect(websocket)


async def heartbeat_publisher(app) -> None:
    """Publica heartbeat a cada 30s para o painel saber que o backend esta vivo."""
    while True:
        await asyncio.sleep(30)
        await bus.publish("heartbeat", {
            "scanner_paused": getattr(app.state, "scanner_paused", False),
            "real_armed": getattr(app.state, "real_armed", False),
        })
