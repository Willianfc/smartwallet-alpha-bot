"""Worker do Quant Lab: rotula candidatos maduros continuamente e retreina
o modelo em intervalo configuravel. Retreino NAO promove nada - promocao
e' gate manual via API e so passa nos criterios quantitativos.
"""

from __future__ import annotations

import asyncio
import logging

from ..database import session_scope
from ..services import settings_service as svc
from . import service as qsvc

logger = logging.getLogger(__name__)


async def run_quant_worker(app, label_interval_s: int = 60) -> None:
    last_train = 0.0
    import time
    while True:
        with session_scope() as session:
            enabled = svc.get_value(session, "quant_lab_enabled", True)
            retrain_s = svc.get_value(session, "quant_retrain_s", 3600)
        try:
            if not enabled or app.state.scanner_paused:
                await asyncio.sleep(10)
                continue
            stats = await asyncio.to_thread(
                qsvc.ql.label_pending_candidates)
            if stats["labeled"] or stats["no_data"]:
                logger.info("quant labels: %s", stats)
            if time.time() - last_train >= retrain_s:
                # train_cycle e' CPU-bound (sklearn) - thread separada
                # para nao congelar o event loop durante o fit
                def _train():
                    with session_scope() as session:
                        return qsvc.train_cycle(session)
                out = await asyncio.to_thread(_train)
                last_train = time.time()
                if out.get("status") not in ("no_data",):
                    logger.info("quant train: %s", {
                        k: v for k, v in out.items() if k != "folds"})
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("quant_worker erro")
        await asyncio.sleep(label_interval_s)
