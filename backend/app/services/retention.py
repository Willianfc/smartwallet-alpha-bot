"""Retencao incremental: evita crescimento ilimitado do SQLite sem tocar em
dados usados por labels/treino.

- wallet_snapshots: historico antigo (> 7 dias) e snapshots vazios (n_cycles=0)
- api_events: > 3 dias
- token_snapshots.raw: payload cru da API que nada le

Cada passo varre uma janela de ids (cursor, custo limitado) com lock de
escrita curto. O arquivo nao encolhe sem VACUUM; as paginas liberadas sao
reaproveitadas, entao o crescimento para.
"""

from __future__ import annotations

import logging

from sqlalchemy import text

from ..core.time import now_ms
from ..database import write_session

logger = logging.getLogger(__name__)

WINDOW = 20_000
MAX_WINDOWS = 3
DAY_MS = 86_400_000
_cursors: dict[str, int] = {}

# (tabela, comando por janela de ids [:lo, :hi])
_STEPS = {
    "wallet_snapshots": (
        "DELETE FROM wallet_snapshots WHERE id > :lo AND id <= :hi "
        "AND (ts < :w_old OR json_extract(metrics, '$.n_cycles') = 0)"),
    "api_events": (
        "DELETE FROM api_events WHERE id > :lo AND id <= :hi AND ts < :a_old"),
    "token_snapshots": (
        "UPDATE token_snapshots SET raw = NULL WHERE id > :lo AND id <= :hi "
        "AND raw IS NOT NULL"),
}


def prune_once() -> dict:
    params = {"w_old": now_ms() - 7 * DAY_MS, "a_old": now_ms() - 3 * DAY_MS}
    out = {}
    for table, sql in _STEPS.items():
        out[table] = 0
        for _ in range(MAX_WINDOWS):
            lo = _cursors.get(table, 0)
            with write_session() as session:
                hi = session.execute(text(
                    f"SELECT max(id) FROM (SELECT id FROM {table} WHERE id > :lo "
                    "ORDER BY id LIMIT :w)"), {"lo": lo, "w": WINDOW}).scalar()
                if hi is None:
                    _cursors[table] = 0  # fim da tabela: recomeca no proximo ciclo
                    break
                out[table] += session.execute(
                    text(sql), {**params, "lo": lo, "hi": hi}).rowcount or 0
            _cursors[table] = hi
    if any(out.values()):
        logger.info("retention: %s", out)
    return out
