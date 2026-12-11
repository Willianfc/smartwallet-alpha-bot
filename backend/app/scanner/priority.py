"""Fila de prioridade do scanner.

Score de prioridade combina (pesos iniciais = hipotese, configuraveis):
- atividade recente (volume m5, txns m5)
- recencia da descoberta (tokens novos merecem atencao)
- flags: posicao aberta, evento de smart wallet, watch

A fila decide quais mints recebem update de mercado no ciclo
(o batch DexScreener aceita 30/chamada) e quais pares sao ingeridos.
"""

from __future__ import annotations

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..core.time import now_ms
from ..models.token import Token, TokenSnapshot
from ..models.execution import Position

HOUR_MS = 3_600_000


def priority_score(token: Token, snap: TokenSnapshot | None,
                   has_position: bool, has_wallet_event: bool) -> float:
    score = 0.0
    if snap:
        vol = snap.volume_m5 or 0.0
        txns = (snap.buys_m5 or 0) + (snap.sells_m5 or 0)
        # log1p comprime caudas - um volume absurdo nao domina tudo
        import math
        score += 3.0 * math.log1p(vol / 1000.0)
        score += 1.5 * math.log1p(txns)
        if (snap.buys_m5 or 0) > 0 and (snap.sells_m5 or 0) > 0:
            score += 1.0  # fluxo bidirecional = mercado vivo
    age_ms = now_ms() - token.first_seen_ms
    if age_ms < HOUR_MS:
        score += 4.0 * (1 - age_ms / HOUR_MS)  # novidade decai em 1h
    if has_position:
        score += 100.0  # posicao aberta sempre no topo
    if has_wallet_event:
        score += 20.0
    return round(score, 3)


def compute_queue(session: Session, limit: int = 100) -> list[dict]:
    """Ranqueia tokens ativos. Posicoes abertas sempre primeiro."""
    tokens = session.scalars(
        select(Token).where(Token.status == "active").order_by(desc(Token.first_seen_ms)).limit(2000)
    ).all()

    # ultimo snapshot por token via indice (token_id, ts): N lookups baratos,
    # sem varrer a tabela inteira (GROUP BY max(ts) leva minutos com cache frio)
    latest_snap: dict[int, TokenSnapshot] = {}
    for t in tokens:
        snap = session.scalar(
            select(TokenSnapshot).where(TokenSnapshot.token_id == t.id)
            .order_by(desc(TokenSnapshot.ts)).limit(1))
        if snap:
            latest_snap[t.id] = snap

    open_mints = set(session.scalars(
        select(Position.mint).where(Position.state == "open")
    ).all())

    queue = []
    for t in tokens:
        s = priority_score(t, latest_snap.get(t.id), t.mint in open_mints, False)
        queue.append({"token_id": t.id, "mint": t.mint, "symbol": t.symbol,
                      "score": s})
    queue.sort(key=lambda x: x["score"], reverse=True)
    return queue[:limit]
