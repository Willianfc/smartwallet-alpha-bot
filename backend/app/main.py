"""FastAPI app - SmartWallet Alpha Bot.

Boot:
1. Cria diretorios de dados/segredos (fora de pastas sincronizadas).
2. Configura logging com mascara de segredos.
3. Aplica migrations (alembic upgrade head).
4. Seed de settings.
5. Sobe workers (heartbeat) e API.

Regras de seguranca:
- Bind em 127.0.0.1 por padrao.
- Endpoints de escrita exigem X-API-Token.
- Execucao real desarmada a cada boot (app.state.real_armed = False).
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from . import __version__
from .api import data, health, logs, quant as quant_api, scanner as scanner_api, settings as settings_api, system, wallets, ws
from .config import generate_ephemeral_token, get_settings
from .core.logging import setup_logging
from .database import apply_migrations, session_scope
from .middleware import SecretAuthMiddleware
from .models.system import SystemLog
from .services import settings_service as svc
from .core.time import now_ms

logger = logging.getLogger("swab")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    setup_logging(s.resolved_log_dir, s.log_level)

    # Token efemero se API_TOKEN nao configurada (dev local).
    app.state.api_token = s.api_token or generate_ephemeral_token()
    if not s.api_token:
        logger.warning(
            "API_TOKEN nao configurada. Token efemero desta sessao: %s",
            app.state.api_token,
        )
    app.state.real_armed = False  # SEMPRE desarmado no boot
    app.state.scanner_paused = False

    apply_migrations()
    with session_scope() as session:
        n = svc.seed_defaults(session)
        if n:
            logger.info("Seed de %d settings defaults", n)
        session.add(SystemLog(
            ts=now_ms(), level="INFO", logger="boot",
            message=f"SmartWallet Alpha Bot v{__version__} iniciado",
            context={
                "data_dir": str(s.data_dir),
                "db": str(s.resolved_db_path),
                "mode": "real_enabled" if s.enable_real_trading else "paper_only",
                "real_armed": False,
            },
        ))
    logger.info("Backend pronto. DATA_DIR=%s DB=%s", s.data_dir, s.resolved_db_path)

    # ---- Workers (FASE 2) ----
    from .ingestion.candles import candle_loop
    from .ingestion.ingestor import ingestion_loop
    from .integrations.dexscreener import DexScreenerClient
    from .scanner.discovery import discovery_loop
    from .scanner.market import market_loop
    from .scanner.watchlist import get_watched_pairs
    from .workers.runner import Supervisor

    sup = Supervisor()
    dex = DexScreenerClient()
    sup.start("heartbeat", lambda: ws.heartbeat_publisher(app))
    sup.start("discovery", lambda: discovery_loop(app, dex))
    sup.start("market", lambda: market_loop(app, dex))

    def watched_pairs() -> list[str]:
        with session_scope() as sess:
            if not svc.get_value(sess, "ingestion_enabled", True):
                return []
            max_pairs = int(svc.get_value(sess, "ingestion_max_pairs", 30))
        return get_watched_pairs(max_pairs)

    sup.start("ingestion", lambda: ingestion_loop(app, watched_pairs))
    sup.start("candles", lambda: candle_loop())

    # ---- Wallet Engine (FASE 3) ----
    from .wallet_engine.engine import run_wallet_engine, run_wallet_monitor
    sup.start("wallet_engine", lambda: run_wallet_engine(app))
    sup.start("wallet_monitor", lambda: run_wallet_monitor(app))

    # ---- Match + Paper (FASE 4) ----
    from .execution.paper import run_paper_monitor
    from .match_engine.engine import run_match_engine
    sup.start("match_engine", lambda: run_match_engine(app))
    sup.start("paper_monitor", lambda: run_paper_monitor(app))

    # ---- Quant Lab (FASE 5) ----
    from .quant.worker import run_quant_worker
    sup.start("quant_lab", lambda: run_quant_worker(app))
    app.state.supervisor = sup

    try:
        yield
    finally:
        await sup.stop_all()
        await dex.close()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="SmartWallet Alpha Bot", version=__version__, lifespan=lifespan)

    from fastapi.middleware.cors import CORSMiddleware

    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(SecretAuthMiddleware)

    app.include_router(health.router)
    app.include_router(settings_api.router)
    app.include_router(logs.router)
    app.include_router(system.router)
    app.include_router(data.router)
    app.include_router(scanner_api.router)
    app.include_router(wallets.router)
    app.include_router(quant_api.router)
    app.include_router(ws.router)
    return app


app = create_app()
