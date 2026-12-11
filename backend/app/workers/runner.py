"""Supervisor de workers: inicia as tarefas e reinicia com backoff se cairem."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

logger = logging.getLogger(__name__)

TaskFactory = Callable[[], Awaitable]


class Supervisor:
    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task] = {}

    async def run(self, name: str, factory: TaskFactory) -> None:
        backoff = 1.0
        while True:
            try:
                await factory()
                backoff = 1.0
            except asyncio.CancelledError:
                logger.info("worker %s cancelado", name)
                raise
            except Exception:
                logger.exception("worker %s falhou; restart em %.0fs", name, backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 120)

    def start(self, name: str, factory: TaskFactory) -> None:
        self._tasks[name] = asyncio.create_task(self.run(name, factory))

    async def stop_all(self) -> None:
        for name, t in self._tasks.items():
            t.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)
