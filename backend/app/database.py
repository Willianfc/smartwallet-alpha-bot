"""Engine e sessao SQLite.

PRAGMAs obrigatorias (plano.md C.4):
- journal_mode=WAL (leitores nao bloqueiam escritor)
- foreign_keys=ON
- synchronous=NORMAL (durabilidade adequada com WAL)
- busy_timeout=30000 (espera ao inves de falhar em lock)

Escrita: SQLite aceita um escritor por vez. Workers escrevem via sessoes
curtas; o plano preve fila unica de escrita quando a ingestao de ticks chegar.
"""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .config import get_settings

logger = logging.getLogger(__name__)

_engine: Engine | None = None
SessionLocal: sessionmaker | None = None


def get_engine() -> Engine:
    global _engine, SessionLocal
    if _engine is None:
        settings = get_settings()
        settings.ensure_directories()
        _engine = create_engine(
            settings.sqlite_url,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )

        @event.listens_for(_engine, "connect")
        def _set_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA busy_timeout=30000")
            cur.close()

        SessionLocal = sessionmaker(bind=_engine, autoflush=False, expire_on_commit=False)
    return _engine


def get_session() -> Session:
    if SessionLocal is None:
        get_engine()
    return SessionLocal()


@contextmanager
def session_scope() -> Iterator[Session]:
    session = get_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


_WRITE_LOCK = threading.RLock()


@contextmanager
def write_session() -> Iterator[Session]:
    """Sessao para caminhos que ESCREVEM.

    SQLite (mesmo em WAL) aceita um escritor por vez; uma sessao que le e
    depois escreve pode tomar SQLITE_BUSY_SNAPSHOT imediato se outro
    commitou no meio - busy_timeout nao cobre esse caso. Como todos os
    workers vivem no mesmo processo, um lock global serializa os escritores
    e elimina 'database is locked' interno. Leituras continuam livres.
    """
    _WRITE_LOCK.acquire()
    session = get_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
        _WRITE_LOCK.release()


@contextmanager
def write_lock() -> Iterator[None]:
    """Serializa escritas numa sessao ja existente (endpoints de API).

    Adquire o mesmo lock de write_session(). Reentrant (RLock): seguro
    aninhar com codigo que abre write_session() internamente.
    """
    _WRITE_LOCK.acquire()
    try:
        yield
    finally:
        _WRITE_LOCK.release()


def check_db() -> bool:
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        logger.exception("DB health check falhou")
        return False


def apply_migrations() -> None:
    """Roda `alembic upgrade head` programaticamente no boot."""
    from alembic import command
    from alembic.config import Config

    from .config import BACKEND_ROOT

    cfg = Config(str(BACKEND_ROOT / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", get_settings().sqlite_url)
    command.upgrade(cfg, "head")
