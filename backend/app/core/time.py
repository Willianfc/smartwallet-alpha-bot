"""Tempo. Convencao do projeto: timestamps de eventos em epoch milissegundos UTC
(colunas inteiras, faceis de indexar)."""

from __future__ import annotations

from datetime import datetime, timezone


def now_ms() -> int:
    return int(datetime.now(tz=timezone.utc).timestamp() * 1000)


def ms_to_datetime(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def utcnow() -> datetime:
    return datetime.now(tz=timezone.utc)
