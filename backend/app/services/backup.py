"""Backup do SQLite usando a API de backup online (seguro com WAL aberto).

Nunca copiar o arquivo .db diretamente com a conexao aberta.
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from ..config import get_settings

logger = logging.getLogger(__name__)

KEEP_DAILY = 7


def create_backup() -> Path:
    settings = get_settings()
    dest_dir = settings.resolved_backup_dir
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
    dest = dest_dir / f"swab_{stamp}.db"

    src = sqlite3.connect(str(settings.resolved_db_path))
    dst = sqlite3.connect(str(dest))
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    logger.info("Backup criado: %s", dest)

    _rotate(dest_dir)
    return dest


def _rotate(dest_dir: Path) -> None:
    backups = sorted(dest_dir.glob("swab_*.db"), reverse=True)
    for old in backups[KEEP_DAILY:]:
        old.unlink(missing_ok=True)


def verify_backup(path: Path) -> bool:
    """Teste de restauracao basico: abre e verifica integridade."""
    try:
        conn = sqlite3.connect(str(path))
        result = conn.execute("PRAGMA integrity_check").fetchone()
        conn.close()
        return result is not None and result[0] == "ok"
    except sqlite3.Error:
        return False
