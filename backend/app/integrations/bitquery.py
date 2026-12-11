"""Bitquery (GraphQL HTTP + subscriptions WebSocket).

Streams e volume geralmente exigem plano pago - verificar pontos disponiveis.
Adapter implementa consulta e stream; uso efetivo depende do plano.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import AsyncIterator

import websockets

from ..config import get_settings
from .base import BaseIntegration, NotConfiguredError

logger = logging.getLogger(__name__)

# Query exemplo: trades de DEX na Solana para um mint, mais recentes primeiro.
DEX_TRADES_QUERY = """
query ($mint: String!, $limit: Int!, $offset: Int!) {
  Solana {
    DEXTradeByTokens(
      limit: {count: $limit, offset: $offset}
      orderBy: {descending: Block_Time}
      where: {Trade: {Currency: {MintAddress: {is: $mint}}}}
    ) {
      Block { Time Slot }
      Transaction { Signature Signer }
      Trade {
        Dex { ProgramAddress ProtocolName }
        Market { MarketAddress }
        Side { Amount Currency { MintAddress Symbol } }
        Amount
        Currency { MintAddress Symbol }
        PriceInUSD
      }
    }
  }
}
"""


class BitqueryClient(BaseIntegration):
    name = "bitquery"
    rate_per_sec = 1.0
    burst = 3.0

    def __init__(self, client=None) -> None:
        s = get_settings()
        self.base_url = s.bitquery_base_url
        self.token = s.bitquery_token
        super().__init__(client)

    def default_headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.token:
            h["Authorization"] = f"Bearer {self.token}"
        return h

    def _require_token(self) -> None:
        if not self.token:
            raise NotConfiguredError("BITQUERY_TOKEN nao configurado")

    async def query(self, graphql: str, variables: dict) -> dict:
        self._require_token()
        data = await self.post("/graphql", json={"query": graphql, "variables": variables})
        if isinstance(data, dict) and data.get("errors"):
            raise BitqueryError(data["errors"])
        return (data or {}).get("data", {})

    async def dex_trades(self, mint: str, limit: int = 100, offset: int = 0) -> list[dict]:
        data = await self.query(DEX_TRADES_QUERY,
                                {"mint": mint, "limit": limit, "offset": offset})
        return (((data or {}).get("Solana") or {}).get("DEXTradeByTokens")) or []

    async def subscribe(self, graphql: str, variables: dict) -> AsyncIterator[dict]:
        """Subscription GraphQL via WS (protocolo graphql-ws).

        Nota: streams consomem pontos do plano - usar so se viavel.
        """
        self._require_token()
        ws_url = self.base_url.replace("https://", "wss://").replace("http://", "ws://")
        delay = 1.0
        while True:
            try:
                async with websockets.connect(
                    f"{ws_url}/graphql", subprotocols=["graphql-ws"],
                    ping_interval=20,
                ) as ws:
                    await ws.send(json.dumps({
                        "type": "connection_init",
                        "payload": {"headers": {"Authorization": f"Bearer {self.token}"}},
                    }))
                    await ws.recv()  # connection_ack
                    await ws.send(json.dumps({
                        "id": "1", "type": "subscribe",
                        "payload": {"query": graphql, "variables": variables},
                    }))
                    delay = 1.0
                    async for raw in ws:
                        msg = json.loads(raw)
                        if msg.get("type") == "next":
                            yield msg.get("payload", {}).get("data", {})
            except (websockets.WebSocketException, OSError) as e:
                logger.warning("Bitquery stream caiu (%s); retry %.0fs", e, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)


class BitqueryError(Exception):
    pass
