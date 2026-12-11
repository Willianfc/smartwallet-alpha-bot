"""Base do ORM.

Convencoes:
- Timestamps de eventos: Integer epoch ms UTC.
- Valores monetarios on-chain: Integer em unidades base (lamports/atomics)
  ou TEXT para uint64 arbitrario; derivados em REAL para analise.
- Colunas `payload`/`details`/`metrics`/`context` sao JSON serializado.
"""

from __future__ import annotations

from sqlalchemy import JSON, Integer
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    """created_at em epoch ms, preenchido no repository/service."""

    created_at: Mapped[int] = mapped_column(Integer, nullable=False)


def JSONColumn(**kwargs):
    return mapped_column(JSON, **kwargs)
