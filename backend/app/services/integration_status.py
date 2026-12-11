"""Status das integracoes externas.

Estados: not_configured | configured | ok | degraded | down.
Na FASE 1, sem chamadas de rede: reporta apenas configuracao.
Probes reais chegam na FASE 2 junto com os adapters.
"""

from __future__ import annotations

from ..config import Settings

PUBLIC_RPC = "https://api.mainnet-beta.solana.com"


def integrations_status(s: Settings) -> list[dict]:
    def state(configured: bool, extra: str = "") -> str:
        return "configured" if configured else "not_configured"

    return [
        {
            "name": "dexscreener",
            "state": "ok",  # API publica sem chave; probe real na fase 2
            "requires": "none",
            "notes": "Limites: 60 req/min (perfis/boosts/metas); pares/tokens a confirmar na implementacao",
        },
        {
            "name": "solana_rpc",
            "state": "ok" if (s.solana_rpc_http != PUBLIC_RPC or s.helius_api_key
                              or s.alchemy_api_key or s.tatum_api_key
                              or s.chainstack_token or s.getblock_url)
            else "degraded",
            "requires": "recommended",
            "notes": "Pool com failover (SOLANA_RPC_ORDER); detalhes em rpc_pool. "
                     "Sem key de provedor so o RPC publico (dev)",
        },
        {
            "name": "pumpfun",
            "state": state(bool(s.pumpfun_api_key)),
            "requires": "approval + key",
            "notes": "Solicitar em developers.pump.fun; 2 req/s, 50k/dia",
        },
        {
            "name": "bitquery",
            "state": state(bool(s.bitquery_token)),
            "requires": "account + token (streams pagos)",
            "notes": "Historico e streams de trades; verificar plano/pontos",
        },
        {
            "name": "helius",
            "state": state(bool(s.helius_api_key)),
            "requires": "api key",
            "notes": "Parsed transactions e webhooks; free tier limitado",
        },
        {
            "name": "jupiter",
            "state": "ok" if s.jupiter_api_key else "degraded",
            "requires": "key recomendada",
            "notes": "Sem key: 0.5 req/s - insuficiente para producao",
        },
        {
            "name": "rugcheck",
            "state": "ok",
            "requires": "none (verificar rotas autenticadas)",
            "notes": "Complementa verificacoes proprias de seguranca",
        },
        {
            "name": "geckoterminal",
            "state": "ok",
            "requires": "none",
            "notes": "Fallback de OHLCV; limites baixos",
        },
    ]
