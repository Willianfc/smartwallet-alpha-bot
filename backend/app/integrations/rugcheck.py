"""RugCheck.xyz - analise de risco de tokens (complementar as verificacoes proprias)."""

from __future__ import annotations

from ..config import get_settings
from .base import BaseIntegration


class RugCheckClient(BaseIntegration):
    name = "rugcheck"
    rate_per_sec = 0.5
    burst = 2.0

    def __init__(self, client=None) -> None:
        self.base_url = get_settings().rugcheck_base_url
        super().__init__(client)

    async def report(self, mint: str) -> dict | None:
        """GET /v1/tokens/{mint}/report - score de risco e checks do RugCheck."""
        data = await self.get(f"/v1/tokens/{mint}/report", cache_ttl=300)
        return data if isinstance(data, dict) else None

    async def report_summary(self, mint: str) -> dict | None:
        data = await self.get(f"/v1/tokens/{mint}/report/summary", cache_ttl=300)
        return data if isinstance(data, dict) else None
