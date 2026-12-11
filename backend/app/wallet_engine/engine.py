"""Wallet Engine - orquestracao do ciclo completo.

Pipeline por rodada:
1. discover_from_swaps  (early buyers de vencedores)
2. backfill_wallet      (historico RPC das candidatas - async)
3. label_bots           (heuristicas nao-copiaveis)
4. rebuild_positions    (ciclos de posicao + PnL)
5. rebuild_timing_events(timing vs candles)
6. build_co_buy_edges   (grafo / clusters / N_eff)
7. update_rankings      (Trader Score + rankings)
"""

from __future__ import annotations

import asyncio
import logging

from sqlalchemy import select

from ..database import session_scope, write_session
from ..integrations.solana_rpc import SolanaRpc
from ..models.wallet import Wallet
from ..services import settings_service as svc

logger = logging.getLogger(__name__)

MAX_BACKFILL_PER_CYCLE = 5
# processamento local (import/labels/positions) e barato: sem RPC. A fila
# cresceu com a descoberta em massa via gTFA (~1.4k wallets/dia) - 25/ciclo
# levaria dias p/ convergir. Backfill RPC segue capado acima.
MAX_NEW_WALLETS_PER_CYCLE = 150


async def wallet_engine_cycle(rpc: SolanaRpc | None = None) -> dict:
    from .backfill import backfill_wallet, import_from_dex_swaps
    from .bots import label_bots
    from .discovery import discover_from_swaps
    from .graph import build_co_buy_edges
    from .positions import rebuild_positions
    from .score import update_rankings
    from .timing import rebuild_timing_events

    report: dict = {"phase": "wallet_engine"}
    # etapas sincronas pesadas rodam em thread: nao bloqueiam o event loop
    report["discovery"] = await asyncio.to_thread(discover_from_swaps)

    with session_scope() as session:
        # fila drena wallets ainda nao rankeadas (mais antigas primeiro);
        # quando zerar, recicla as mais antigas para atualizar scores
        from ..core.time import now_ms
        from ..models.wallet import WalletRanking
        ranked = select(WalletRanking.wallet_id).where(
            WalletRanking.ts > now_ms() - 86_400_000).scalar_subquery()
        candidates = session.scalars(
            select(Wallet).where(Wallet.is_bot == False)  # noqa: E712
            .where(~Wallet.id.in_(ranked))
            .order_by(Wallet.first_seen_ms.asc())
            .limit(MAX_NEW_WALLETS_PER_CYCLE)
        ).all()
        if not candidates:
            candidates = session.scalars(
                select(Wallet).where(Wallet.is_bot == False)  # noqa: E712
                .order_by(Wallet.first_seen_ms.asc())
                .limit(50)
            ).all()
        cand_ids = [(w.id, w.status) for w in candidates]

    # 1) importa swaps ja persistidos (gratis, sem RPC)
    report["imported"] = {}
    for wid, _ in cand_ids:
        report["imported"][wid] = await asyncio.to_thread(
            import_from_dex_swaps, wid)

    # 2) backfill RPC: historico fora dos pares monitorados.
    #    RPC publico nao sustenta deep backfill - manter limite baixo.
    if rpc:
        report["backfill"] = []
        for wid, status in cand_ids[:MAX_BACKFILL_PER_CYCLE]:
            if status == "observed":
                try:
                    bf = await backfill_wallet(rpc, wid, max_signatures=30)
                    report["backfill"].append({"wallet_id": wid, **bf})
                except Exception as e:
                    logger.warning("backfill %s: %s", wid, e)

    report["labels"] = {}
    report["positions"] = {}
    for wid, _ in cand_ids:
        labs = await asyncio.to_thread(label_bots, wid)
        if labs:
            report["labels"][wid] = labs
        report["positions"][wid] = await asyncio.to_thread(
            rebuild_positions, wid)

    report["timing"] = await asyncio.to_thread(rebuild_timing_events)
    report["graph"] = await asyncio.to_thread(build_co_buy_edges)
    report["rankings"] = await asyncio.to_thread(update_rankings)
    await asyncio.to_thread(_promote_scored_wallets)
    from ..services.retention import prune_once
    report["retention"] = await asyncio.to_thread(prune_once)
    return report


def _promote_scored_wallets() -> None:
    """Wallets com score >= trader_score_min sobem de 'observed' para 'watch'."""
    from ..models.wallet import WalletRanking

    with write_session() as session:
        threshold = svc.get_value(session, "trader_score_min", 80.0)
        latest_ts = session.scalar(
            select(WalletRanking.ts).order_by(WalletRanking.ts.desc()).limit(1))
        if not latest_ts:
            return
        top = session.execute(
            select(WalletRanking.wallet_id, WalletRanking.score)
            .where(WalletRanking.ts == latest_ts)
            .where(WalletRanking.scope == "overall")
        ).all()
        for wid, score in top:
            if score is None or score < threshold:
                continue
            w = session.get(Wallet, wid)
            if w and w.status == "observed":
                w.status = "watch"
                logger.info("wallet %s promovida a watch (score %.1f)",
                            w.address[:8], score)


async def run_wallet_engine(app, interval_s: int | None = None) -> None:
    rpc = SolanaRpc()
    while True:
        with session_scope() as session:
            enabled = svc.get_value(session, "wallet_engine_enabled", True)
            interval = interval_s or svc.get_value(
                session, "wallet_engine_interval_s", 300)
        try:
            if not enabled or app.state.scanner_paused:
                await asyncio.sleep(10)
                continue
            report = await wallet_engine_cycle(rpc)
            logger.info("wallet_engine: %s",
                        {k: v for k, v in report.items()
                         if k in ("discovery", "timing", "graph", "rankings")})
        except Exception:
            logger.exception("wallet_engine cycle failed")
        await asyncio.sleep(interval)


async def run_wallet_monitor(app, interval_s: int | None = None) -> None:
    """Monitor adaptativo: wallets 'watch'/'qualified' poll a cada ciclo."""
    from .backfill import poll_wallet

    rpc = SolanaRpc()
    while True:
        with session_scope() as session:
            enabled = svc.get_value(session, "wallet_monitor_enabled", True)
            interval = interval_s or svc.get_value(
                session, "wallet_monitor_interval_s", 60)
        try:
            if not enabled or app.state.scanner_paused:
                await asyncio.sleep(10)
                continue
            with session_scope() as session:
                q = session.scalars(
                    select(Wallet.id)
                    .where(Wallet.status.in_(["watch", "qualified"]))
                    .where(Wallet.is_bot == False)  # noqa: E712
                ).all()
            for wid in q[:50]:
                try:
                    await poll_wallet(rpc, wid)
                except Exception:
                    logger.debug("poll wallet %s falhou", wid)
        except Exception:
            logger.exception("wallet_monitor failed")
        await asyncio.sleep(interval)
