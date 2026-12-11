"""Health checks: processo, DB, disco, relogio, integracoes."""

from __future__ import annotations

import shutil
import time
from datetime import datetime, timezone

from fastapi import APIRouter, Request

from ..config import get_settings
from ..database import check_db
from ..integrations.solana_rpc import get_pool
from ..services.integration_status import integrations_status

router = APIRouter(tags=["system"])

_started_at = time.time()


@router.get("/api/health")
def health(request: Request) -> dict:
    s = get_settings()
    db_ok = check_db()
    disk = shutil.disk_usage(s.data_dir) if s.data_dir.exists() else None

    clock_skew_ms = int((datetime.now(tz=timezone.utc).timestamp() - time.time()) * 1000)

    return {
        "status": "ok" if db_ok else "degraded",
        "version": request.app.version,
        "uptime_s": int(time.time() - _started_at),
        "time_utc": datetime.now(tz=timezone.utc).isoformat(),
        "clock_skew_ms": clock_skew_ms,
        "db": {"ok": db_ok, "path": str(s.resolved_db_path)},
        "data_dir": str(s.data_dir),
        "disk_free_gb": round(disk.free / 1e9, 2) if disk else None,
        "mode": "real_enabled" if s.enable_real_trading else "paper_only",
        "real_trading_armed": getattr(request.app.state, "real_armed", False),
        "auth_configured": bool(s.api_token),
        "integrations": integrations_status(s),
        "rpc_pool": get_pool().status(),
    }


@router.get("/api/ping")
def ping() -> dict:
    return {"pong": True}
