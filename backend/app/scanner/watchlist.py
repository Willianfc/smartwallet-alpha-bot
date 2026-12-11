"""Quais pares o ingestor vigia neste momento.

Top-N da fila de prioridade com par primario conhecido + pares de
posicoes abertas (sempre monitorados, independente do ciclo de descoberta).
"""

from __future__ import annotations

from sqlalchemy import select

from ..database import session_scope
from ..models.execution import Position
from ..models.token import Token, TokenPair
from .priority import compute_queue


def get_watched_pairs(max_pairs: int = 30) -> list[str]:
    with session_scope() as session:
        queue = compute_queue(session, limit=max_pairs * 2)
        token_ids = [q["token_id"] for q in queue]
        if not token_ids:
            return []
        rows = session.execute(
            select(TokenPair.pair_address, Token.mint)
            .join(Token, Token.id == TokenPair.token_id)
            .where(TokenPair.token_id.in_(token_ids))
            .where(TokenPair.is_primary == True)  # noqa: E712
        ).all()

        score = {q["mint"]: q["score"] for q in queue}
        pairs = sorted({(p, score.get(m, 0)) for p, m in rows},
                       key=lambda x: x[1], reverse=True)
        return [p for p, _ in pairs[:max_pairs]]


def get_position_pairs() -> list[str]:
    """Pares de posicoes abertas - monitoramento incondicional."""
    with session_scope() as session:
        mints = session.scalars(
            select(Position.mint).where(Position.state == "open")
        ).all()
        if not mints:
            return []
        return session.scalars(
            select(TokenPair.pair_address)
            .join(Token, Token.id == TokenPair.token_id)
            .where(Token.mint.in_(mints))
            .where(TokenPair.is_primary == True)  # noqa: E712
        ).all()
