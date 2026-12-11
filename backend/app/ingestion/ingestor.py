"""Ingestor de swaps por polling.

Por que polling e nao so WS: getSignaturesForAddress(pair) a cada ~10s cobre
as mesmas transacoes, funciona em RPC publico e e robusto a reconexao.
WS (logs_subscribe) fica para o monitor de wallets na FASE 3.

Fluxo por par monitorado:
1. getSignaturesForAddress(pair, limit=25)
2. Filtra assinaturas ja vistas (cache em memoria + unique no banco)
3. getTransaction(jsonParsed) -> parse_swaps -> dex_swaps (idempotente)
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import deque

from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..core.time import now_ms
from ..database import session_scope, write_session
from ..integrations.solana_rpc import SolanaRpc
from ..models.token import DexSwap
from .swap_parser import parse_swaps

logger = logging.getLogger(__name__)

SEEN_CACHE_MAX = 20_000
POLL_LIMIT = 50
# getTransaction domina o consumo de RPC: em par quente cada poll pode
# trazer 50 assinaturas novas. Cap por poll - prioriza as MAIS ANTIGAS
# (cauda da lista, que vem newest-first) porque early buyers sao o
# sinal de descoberta. O excedente e descartado (amostragem honesta;
# buscar tudo estouraria a quota dos provedores free).
MAX_TX_PER_POLL = 8
MAX_PAIR_INTERVAL_S = 300.0


class SwapIngestor:
    def __init__(self, rpc: SolanaRpc | None = None) -> None:
        self.rpc = rpc or SolanaRpc()
        self._seen: deque[str] = deque(maxlen=SEEN_CACHE_MAX)
        self._seen_set: set[str] = set()
        # agenda adaptativa por par: sem atividade o intervalo dobra ate o
        # teto; qualquer assinatura nova volta ao intervalo base (early
        # buyers continuam capturados com latencia baixa em pares quentes)
        self._next_poll: dict[str, float] = {}
        self._interval: dict[str, float] = {}
        self.stats = {"pairs": 0, "tx_fetched": 0, "swaps": 0, "errors": 0}

    def _mark_seen(self, sig: str) -> bool:
        if sig in self._seen_set:
            return False
        if len(self._seen) >= SEEN_CACHE_MAX:
            self._seen_set.discard(self._seen[0])
        self._seen.append(sig)
        self._seen_set.add(sig)
        return True

    async def poll_pair(self, pair_address: str, limit: int = POLL_LIMIT) -> int:
        """Uma rodada de ingestao para um par. Retorna n de assinaturas novas."""
        try:
            sigs = await self.rpc.get_signatures_for_address(pair_address, limit=limit)
        except Exception as e:
            self.stats["errors"] += 1
            logger.debug("sigs %s: %s", pair_address[:8], e)
            return 0

        unseen = []
        for s in sigs:
            sig = s.get("signature")
            if not sig or s.get("err") or not self._mark_seen(sig):
                continue
            unseen.append(sig)
        new = len(unseen)
        if not unseen:
            return 0

        # Caminho barato (Helius): 1 chamada traz ate 100 txs completas por
        # ~10 creditos. So vale a pena com >=10 sigs novas (abaixo disso o
        # getTransaction individual sai mais barato que o minimo de 10cr).
        pairs: list[tuple[str | None, dict]] | None = None
        if len(unseen) >= 10 and self.rpc.helius_available():
            try:
                r = await self.rpc.get_transactions_for_address(
                    pair_address, limit=min(max(len(unseen), 20), 100))
                pairs = [
                    (tx.get("signature") or (
                        (tx.get("transaction") or {}).get("signatures")
                        or [None])[0], tx)
                    for tx in (r.get("data") or [])
                ]
            except Exception as e:
                self.stats["errors"] += 1
                logger.debug("gTFA %s: %s", pair_address[:8], e)
                pairs = None

        if pairs is None:
            # fallback universal: getTransaction por assinatura, cap por poll,
            # oldest-first (early buyers sao o sinal de descoberta)
            pairs = []
            for sig in reversed(unseen):
                if len(pairs) >= MAX_TX_PER_POLL:
                    break
                try:
                    tx = await self.rpc.get_transaction(sig)
                except Exception as e:
                    self.stats["errors"] += 1
                    logger.debug("getTransaction %s: %s", sig[:12], e)
                    continue
                if tx:
                    pairs.append((sig, tx))

        for sig, tx in pairs:
            if sig:
                self._mark_seen(sig)
            self.stats["tx_fetched"] += 1
            swaps = parse_swaps(tx, signature=sig)
            if swaps:
                await asyncio.to_thread(self._persist, swaps)
        return new

    def _persist(self, swaps: list[dict]) -> int:
        """INSERT OR IGNORE - dedup por (signature, ix_index)."""
        rows = [
            {k: v for k, v in sw.items() if k in DexSwap.__table__.columns}
            for sw in swaps
        ]
        if not rows:
            return 0
        try:
            with write_session() as session:
                stmt = sqlite_insert(DexSwap).values(rows)
                stmt = stmt.on_conflict_do_nothing(index_elements=["signature", "ix_index"])
                result = session.execute(stmt)
                n = result.rowcount or 0
            self.stats["swaps"] += n
            return n
        except Exception:
            self.stats["errors"] += 1
            logger.exception("persist dex_swaps falhou")
            return 0

    async def run_once(self, pair_addresses: list[str],
                       base_interval_s: float = 20.0) -> int:
        """Varre os pares devidos. Intervalo por par e adaptativo:
        sem assinaturas novas, dobra ate MAX_PAIR_INTERVAL_S; com atividade,
        volta ao base. Corta ~80% das chamadas de polling em pares frios."""
        self.stats["pairs"] = len(pair_addresses)
        if len(self._next_poll) > 4 * len(pair_addresses):
            live = set(pair_addresses)
            self._next_poll = {p: t for p, t in self._next_poll.items() if p in live}
            self._interval = {p: i for p, i in self._interval.items() if p in live}
        now = time.monotonic()
        total = 0
        for pair in pair_addresses:
            if now < self._next_poll.get(pair, 0.0):
                continue
            n = await self.poll_pair(pair)
            total += n
            iv = self._interval.get(pair, base_interval_s)
            iv = base_interval_s if n > 0 else min(iv * 2, MAX_PAIR_INTERVAL_S)
            self._interval[pair] = iv
            self._next_poll[pair] = now + iv
        return total


async def ingestion_loop(app, get_watched_pairs, sweep_s: float = 5.0) -> None:
    """Loop de ingestao: respeita scanner_paused e erros com backoff.

    A varredura roda a cada `sweep_s`; cada par so e consultado quando
    vence o seu intervalo adaptativo (base = ingestion_interval_s)."""
    from ..services import settings_service as svc

    ingestor = SwapIngestor()
    backoff = 1.0
    while True:
        try:
            if getattr(app.state, "scanner_paused", False):
                await asyncio.sleep(5)
                continue
            with session_scope() as sess:
                base = float(svc.get_value(sess, "ingestion_poll_s", 20))
            pairs = get_watched_pairs()
            if pairs:
                await ingestor.run_once(pairs, base_interval_s=base)
            app.state.ingestor_stats = dict(ingestor.stats)
            backoff = 1.0
            await asyncio.sleep(sweep_s)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("ingestion_loop erro; retry %.0fs", backoff)
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 120)
