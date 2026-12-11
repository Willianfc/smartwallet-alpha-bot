"""DexScreener API (publica, sem key).

Rotas usadas (docs.dexscreener.com):
- /token-profiles/latest/v1        (60 req/min) - descoberta
- /token-boosts/latest/v1          (60 req/min) - descoberta
- /latest/dex/search               - busca
- /latest/dex/pairs/{chain}/{pair} - detalhe de par
- /token-pairs/v1/{chain}/{token}  - todos os pares de um token
- /tokens/v1/{chain}/{addrs}       - ate 30 mints por chamada (market data em lote)
- /orders/v1/{chain}/{token}       - boosts pagos

Sem OHLCV nem lista de trades na API publica (plano.md G3).
"""

from __future__ import annotations

from ..config import get_settings
from .base import BaseIntegration


class DexScreenerClient(BaseIntegration):
    name = "dexscreener"
    # Conservador: bem abaixo dos limites publicados.
    rate_per_sec = 0.9
    burst = 3.0
    timeout_s = 15.0

    def __init__(self, client=None) -> None:
        self.base_url = get_settings().dexscreener_base_url
        super().__init__(client)

    # ---- Descoberta ----
    async def latest_profiles(self) -> list[dict]:
        data = await self.get("/token-profiles/latest/v1", cache_ttl=30)
        return [p for p in data if p.get("chainId") == "solana"] if isinstance(data, list) else []

    async def latest_boosts(self) -> list[dict]:
        data = await self.get("/token-boosts/latest/v1", cache_ttl=30)
        return [p for p in data if p.get("chainId") == "solana"] if isinstance(data, list) else []

    async def search_pairs(self, query: str) -> list[dict]:
        data = await self.get("/latest/dex/search", params={"q": query})
        pairs = (data or {}).get("pairs") or []
        return [p for p in pairs if p.get("chainId") == "solana"]

    # ---- Market data ----
    async def tokens_batch(self, mints: list[str]) -> list[dict]:
        """Ate 30 mints por chamada. Retorna lista de pares (pode repetir mint)."""
        if not mints:
            return []
        out: list[dict] = []
        for i in range(0, len(mints), 30):
            chunk = mints[i:i + 30]
            data = await self.get(f"/tokens/v1/solana/{','.join(chunk)}", cache_ttl=5)
            if isinstance(data, list):
                out.extend(data)
        return out

    async def token_pairs(self, mint: str) -> list[dict]:
        data = await self.get(f"/token-pairs/v1/solana/{mint}", cache_ttl=30)
        return data if isinstance(data, list) else []

    async def pair_detail(self, pair_address: str) -> dict | None:
        data = await self.get(f"/latest/dex/pairs/solana/{pair_address}", cache_ttl=10)
        pairs = (data or {}).get("pairs") or []
        return pairs[0] if pairs else None

    async def orders(self, mint: str) -> list[dict]:
        data = await self.get(f"/orders/v1/solana/{mint}", cache_ttl=60)
        return data if isinstance(data, list) else []


def pick_primary_pair(pairs: list[dict], mint: str) -> dict | None:
    """Melhor par para o mint: maior liquidez em USD, quote SOL/USDC."""
    cands = [p for p in pairs if p.get("baseToken", {}).get("address") == mint]
    if not cands:
        cands = pairs
    if not cands:
        return None
    return max(cands, key=lambda p: (p.get("liquidity") or {}).get("usd") or 0)


def normalize_pair(p: dict) -> dict:
    """Payload DexScreener -> campos internos."""
    base = p.get("baseToken") or {}
    quote = p.get("quoteToken") or {}
    vol = p.get("volume") or {}
    txns = p.get("txns") or {}
    m5 = txns.get("m5") or {}
    chg = p.get("priceChange") or {}
    liq = p.get("liquidity") or {}
    return {
        "mint": base.get("address"),
        "symbol": base.get("symbol"),
        "name": base.get("name"),
        "dex": p.get("dexId"),
        "pair_address": p.get("pairAddress"),
        "quote_mint": quote.get("address"),
        "price_usd": _f(p.get("priceUsd")),
        "price_sol": _f(p.get("priceNative")),
        "liquidity_usd": _f(liq.get("usd")),
        "mcap_usd": _f(p.get("marketCap")),
        "fdv_usd": _f(p.get("fdv")),
        "volume_m5": _f(vol.get("m5")),
        "volume_h1": _f(vol.get("h1")),
        "volume_h6": _f(vol.get("h6")),
        "volume_h24": _f(vol.get("h24")),
        "buys_m5": m5.get("buys"),
        "sells_m5": m5.get("sells"),
        "change_m5": _f(chg.get("m5")),
        "change_h1": _f(chg.get("h1")),
        "change_h24": _f(chg.get("h24")),
        "pair_created_ms": p.get("pairCreatedAt"),
        "raw": p,
    }


def _f(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
