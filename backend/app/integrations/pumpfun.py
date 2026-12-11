"""Pump.fun developer API (https://api.pump.fun/v1).

Exige aprovacao + Bearer key (server-side apenas).
Limites default: 2 req/s, bucket 120, 50k req/dia UTC.
Scopes: profiles | graph | content | leaderboards | positions | moderation.
"""

from __future__ import annotations

from ..config import get_settings
from .base import BaseIntegration, NotConfiguredError


class PumpFunClient(BaseIntegration):
    name = "pumpfun"
    rate_per_sec = 1.5   # teto 2 rps com margem
    burst = 10.0

    def __init__(self, client=None) -> None:
        s = get_settings()
        self.base_url = s.pumpfun_base_url
        self.api_key = s.pumpfun_api_key
        super().__init__(client)

    def default_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def _require_key(self) -> None:
        if not self.api_key:
            raise NotConfiguredError("PUMPFUN_API_KEY nao configurada (developers.pump.fun)")

    # ---- Leaderboards (leaderboards.read) ----
    async def pnl_leaderboard(self, period: str = "7d") -> list[dict]:
        self._require_key()
        data = await self.get("/pnl-leaderboard", params={"period": period})
        return data if isinstance(data, list) else (data or {}).get("items", [])

    async def top_trader_trades(self, mint: str) -> list[dict]:
        """Trades de contas top-50 num mint - insumo direto do Match Engine."""
        self._require_key()
        data = await self.get(f"/pnl-leaderboard/top-trader-trades/{mint}")
        return data if isinstance(data, list) else (data or {}).get("items", [])

    # ---- Positions (positions.read) ----
    async def user_trades(self, user_id: str, cursor: str | None = None) -> dict:
        self._require_key()
        params = {"cursor": cursor} if cursor else {}
        return await self.get(f"/user-trades/{user_id}", params=params)

    async def user_positions(self, user_id: str) -> dict:
        self._require_key()
        return await self.get(f"/user-positions/{user_id}")

    async def user_portfolio(self, user_id: str) -> dict:
        self._require_key()
        return await self.get(f"/user-portfolio/{user_id}")

    async def mint_positions(self, mint: str) -> dict:
        """Wallets com posicao aberta num mint."""
        self._require_key()
        return await self.get(f"/mint-positions/{mint}")

    async def portfolio_summary(self, user_id: str) -> dict:
        self._require_key()
        return await self.get("/portfolio-summary", params={"userId": user_id})

    # ---- Profiles ----
    async def get_user(self, user_id: str) -> dict:
        self._require_key()
        return await self.get(f"/users/{user_id}")
