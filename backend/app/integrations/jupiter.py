"""Jupiter Swap API V2 (https://api.jup.ag/swap/v2).

FASE 2 usa apenas cotacoes (/order SEM taker = quote only).
Execucao real chega na FASE 6.

- Sem API key: 0.5 req/s (insuficiente p/ producao)
- Com key (x-api-key, portal.jup.ag): limites de producao
"""

from __future__ import annotations

from ..config import get_settings
from .base import BaseIntegration

WSOL = "So11111111111111111111111111111111111111112"
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"


class JupiterClient(BaseIntegration):
    name = "jupiter"
    timeout_s = 15.0

    def __init__(self, client=None) -> None:
        s = get_settings()
        self.base_url = s.jupiter_base_url
        self.api_key = s.jupiter_api_key
        # Sem key: 0.5 rps; com key: folga conservadora.
        self.rate_per_sec = 1.0 if self.api_key else 0.4
        self.burst = 2.0
        super().__init__(client)

    def default_headers(self) -> dict[str, str]:
        return {"x-api-key": self.api_key} if self.api_key else {}

    async def quote(self, input_mint: str, output_mint: str, amount: int,
                    slippage_bps: int | None = None) -> dict | None:
        """Cotacao sem taker -> so quote, nunca transacao."""
        params: dict = {
            "inputMint": input_mint, "outputMint": output_mint,
            "amount": str(amount),
        }
        if slippage_bps is not None:
            params["slippageBps"] = str(slippage_bps)
        data = await self.get("/order", params=params, cache_ttl=3)
        if not isinstance(data, dict) or "outAmount" not in data:
            return None
        return {
            "router": data.get("router"),
            "in_amount": int(data.get("inAmount", 0)),
            "out_amount": int(data.get("outAmount", 0)),
            "fee_bps": data.get("feeBps"),
            "fee_mint": data.get("feeMint"),
            "price_impact_pct": _f(data.get("priceImpactPct")),
            "raw": data,
        }

    async def round_trip(self, mint: str, sol_amount_lamports: int,
                         slippage_bps: int = 300) -> dict | None:
        """SOL->token->SOL no mesmo tamanho: mede custo e executabilidade de saida.

        Retorna custo estimado em bps, ou None se a saida nao existe.
        Gate 'possibilidade de saída' do Match Engine.
        """
        buy = await self.quote(WSOL, mint, sol_amount_lamports, slippage_bps)
        if not buy or buy["out_amount"] <= 0:
            return None
        sell = await self.quote(mint, WSOL, buy["out_amount"], slippage_bps)
        if not sell:
            return {"executable": False, "reason": "sem_rota_venda"}
        gross_loss_lamports = sol_amount_lamports - sell["out_amount"]
        return {
            "executable": True,
            "expected_out": buy["out_amount"],
            "roundtrip_cost_bps": round(10000 * gross_loss_lamports / sol_amount_lamports, 1),
            "buy_price_impact_pct": buy.get("price_impact_pct"),
            "sell_price_impact_pct": sell.get("price_impact_pct"),
            "buy": buy, "sell": sell,
        }


def _f(v) -> float | None:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None
