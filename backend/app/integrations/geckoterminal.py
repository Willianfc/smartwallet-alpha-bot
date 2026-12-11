"""GeckoTerminal API publica - fallback de OHLCV quando nao ha ticks proprios."""

from __future__ import annotations

from ..config import get_settings
from .base import BaseIntegration


class GeckoTerminalClient(BaseIntegration):
    name = "geckoterminal"
    rate_per_sec = 0.4   # limites publicos baixos (~30 req/min)
    burst = 2.0

    def __init__(self, client=None) -> None:
        self.base_url = get_settings().geckoterminal_base_url
        super().__init__(client)

    async def ohlcv(self, pool_address: str, timeframe: str = "minute",
                    aggregate: int = 1, limit: int = 100) -> list[dict]:
        """Candles por pool. timeframe: minute|hour|day."""
        data = await self.get(
            f"/networks/solana/pools/{pool_address}/ohlcv/{timeframe}",
            params={"aggregate": aggregate, "limit": limit, "currency": "usd"},
            cache_ttl=30,
        )
        ohlcv = (((data or {}).get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
        return [
            {"ts": int(row[0]) * 1000, "open": row[1], "high": row[2],
             "low": row[3], "close": row[4], "volume_usd": row[5]}
            for row in ohlcv
        ]

    async def pool_info(self, pool_address: str) -> dict | None:
        data = await self.get(f"/networks/solana/pools/{pool_address}", cache_ttl=30)
        return (data or {}).get("data")
