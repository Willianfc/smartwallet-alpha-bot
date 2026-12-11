"""Helius - parsed transactions, DAS e webhooks.

Free tier limitado; principal fonte para reconstruir historico de wallets
(transacoes parseadas com SWAP ja classificado).
"""

from __future__ import annotations

from ..config import get_settings
from .base import BaseIntegration, NotConfiguredError


class HeliusClient(BaseIntegration):
    name = "helius"
    rate_per_sec = 2.0
    burst = 5.0

    def __init__(self, client=None) -> None:
        self.api_key = get_settings().helius_api_key
        self.base_url = "https://api.helius.xyz"
        self.rpc_url = f"https://mainnet.helius-rpc.com/?api-key={self.api_key}"
        super().__init__(client)

    def _require_key(self) -> None:
        if not self.api_key:
            raise NotConfiguredError("HELIUS_API_KEY nao configurada")

    async def parsed_transactions(self, address: str, limit: int = 100,
                                  before: str | None = None,
                                  tx_type: str | None = None) -> list[dict]:
        """GET /v0/addresses/{address}/transactions - parseado por Helius."""
        self._require_key()
        params: dict = {"api-key": self.api_key, "limit": limit}
        if before:
            params["before"] = before
        if tx_type:
            params["type"] = tx_type
        data = await self.get(f"/v0/addresses/{address}/transactions", params=params)
        return data if isinstance(data, list) else []

    async def wallet_swaps(self, address: str, limit: int = 100,
                           before: str | None = None) -> list[dict]:
        """Apenas transacoes classificadas como SWAP."""
        return await self.parsed_transactions(address, limit=limit,
                                              before=before, tx_type="SWAP")

    async def token_holders(self, mint: str, limit: int = 100) -> list[dict]:
        """Top holders via DAS getTokenAccounts (RPC endpoint da Helius)."""
        self._require_key()
        data = await self.post(f"/?api-key={self.api_key}", json={
            "jsonrpc": "2.0", "id": 1, "method": "getTokenAccounts",
            "params": {"mint": mint, "limit": limit, "options": {"showZeroBalance": False}},
        })
        result = (data or {}).get("result") or {}
        return result.get("token_accounts") or []
