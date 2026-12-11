"""Solana JSON-RPC (HTTP + WebSocket) com failover entre provedores.

HTTP: RpcPool tenta os provedores na ordem de prioridade configurada
(SOLANA_RPC_ORDER); o provedor que esgota credito/limite entra em cooldown
e o proximo assume, voltando sozinho depois.
WS: logsSubscribe por endereco (par de pool) com reconexao.

RPC publico funciona para dev; producao exige provedor com WS confiavel
(Helius/Alchemy/Triton) - ver plano.md G3/G13.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import random
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import httpx
import websockets

from ..config import get_settings
from ..core.time import now_ms
from .base import (
    BaseIntegration, CircuitOpenError, RateLimitedError, TokenBucket,
    record_api_event,
)

logger = logging.getLogger(__name__)


@dataclass
class RpcEndpoint:
    name: str
    url: str
    rate: float
    burst: float
    headers: dict = field(default_factory=dict)
    ws_url: str | None = None
    helius_native: bool = False
    # metodos que exigem historico/arquivo (Chainstack free nao cobre:
    # 403 "Archive requests are not available on your current plan")
    supports_archive: bool = True
    bucket: TokenBucket = field(init=False)
    cooldown_until: float = 0.0
    fail_streak: int = 0
    last_error: str | None = None
    last_ok_ms: int | None = None
    day: str = ""
    calls_today: int = 0
    errors_today: int = 0

    def __post_init__(self) -> None:
        self.bucket = TokenBucket(self.rate, self.burst)

    def available(self) -> bool:
        return time.monotonic() >= self.cooldown_until

    def tick_day(self) -> None:
        d = time.strftime("%Y-%m-%d", time.gmtime())
        if d != self.day:
            self.day, self.calls_today, self.errors_today = d, 0, 0


def build_endpoints(s) -> list[RpcEndpoint]:
    """Monta o pool a partir das keys configuradas, na ordem de prioridade.

    A URL contem a api key (Helius/Alchemy): NUNCA logar a URL, so o nome.
    """
    def helius():
        if not s.helius_api_key:
            return None
        k = s.helius_api_key
        return RpcEndpoint(
            "helius", f"https://mainnet.helius-rpc.com/?api-key={k}",
            rate=6.0, burst=6.0, helius_native=True,
            ws_url=f"wss://mainnet.helius-rpc.com/?api-key={k}")

    def alchemy():
        if not s.alchemy_api_key:
            return None
        k = s.alchemy_api_key
        return RpcEndpoint(
            "alchemy", f"https://solana-mainnet.g.alchemy.com/v2/{k}",
            rate=15.0, burst=15.0,
            ws_url=f"wss://solana-mainnet.g.alchemy.com/v2/{k}")

    def chainstack():
        if not s.chainstack_token:
            return None
        t = s.chainstack_token
        return RpcEndpoint(
            "chainstack",
            f"https://solana-mainnet.core.chainstack.com/{t}",
            rate=8.0, burst=8.0, supports_archive=False,
            ws_url=f"wss://solana-mainnet.core.chainstack.com/{t}")

    def getblock():
        # a URL do endpoint ja contem o access token (nao vai em header)
        if not s.getblock_url:
            return None
        url = s.getblock_url.rstrip("/")
        ws = url.replace("https://", "wss://", 1) if url.startswith("https://") else None
        return RpcEndpoint("getblock", url + "/", rate=5.0, burst=5.0,
                           ws_url=ws + "/" if ws else None)

    def tatum():
        if not s.tatum_api_key:
            return None
        return RpcEndpoint(
            "tatum", "https://solana-mainnet.gateway.tatum.io",
            rate=2.0, burst=2.0, headers={"x-api-key": s.tatum_api_key})

    def public():
        return RpcEndpoint("public", s.solana_rpc_http, rate=4.0, burst=8.0,
                           ws_url=s.solana_rpc_ws)

    makers = {"helius": helius, "alchemy": alchemy, "tatum": tatum,
              "chainstack": chainstack, "getblock": getblock,
              "public": public}
    out: list[RpcEndpoint] = []
    for name in [n.strip().lower() for n in s.solana_rpc_order.split(",")]:
        ep = makers.get(name, lambda: None)()
        if ep and all(e.name != ep.name for e in out):
            out.append(ep)
    return out or [public()]


class RpcUnavailableError(CircuitOpenError):
    """Todos os endpoints do pool estao em cooldown ou falharam."""


# Metodos que consultam historico de transacoes/enderecos - planos free sem
# arquivo (Chainstack) respondem 403. getTransaction entra aqui porque o
# chamador nao sabe a idade da tx a priori.
ARCHIVE_METHODS = {
    "getSignaturesForAddress", "getTransactionsForAddress",
    "getTransaction", "getBlock", "getBlocks", "getBlocksWithLimit",
}


class RpcPool:
    """Failover entre provedores de RPC (um por conta/provedor).

    - 429 / rate limit no JSON-RPC: cooldown exponencial (10s..1h); rajada
      passageira volta em segundos, quota esgotada escala ate 1h
    - 401/402/403: credito esgotado ou key invalida -> cooldown 1h
    - 5xx / timeout / rede: cooldown curto crescente (30s..10min)
    - erro de aplicacao JSON-RPC (ex.: parametro invalido): NAO faz failover
    Um sucesso zera o streak do provedor. Ordem = prioridade configurada.
    """

    def __init__(self, endpoints: list[RpcEndpoint],
                 client: httpx.AsyncClient | None = None) -> None:
        self.endpoints = endpoints
        self._client = client

    async def _http(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(timeout=20.0)
        return self._client

    def _fail(self, ep: RpcEndpoint, reason: str, cooldown_s: float) -> None:
        ep.fail_streak += 1
        ep.errors_today += 1
        ep.last_error = reason
        ep.cooldown_until = time.monotonic() + cooldown_s
        logger.warning("rpc[%s] %s -> cooldown %.0fs (streak %d)",
                       ep.name, reason, cooldown_s, ep.fail_streak)

    async def _log(self, ep: RpcEndpoint, method: str, status: int | None,
                   latency: int, error: str | None, sample: bool) -> None:
        """Erros sempre; sucessos so por amostragem (contadores exatos ficam
        em memoria) - evita gravar ~85k linhas/dia em api_events."""
        if error is None and not sample:
            return
        await asyncio.to_thread(record_api_event, "solana_rpc",
                                f"{ep.name}:{method}", status, latency, error)

    async def request(self, body: dict, helius_only: bool = False) -> dict:
        method = body.get("method", "?")
        client = await self._http()
        needs_archive = method in ARCHIVE_METHODS
        order = [e for e in self.endpoints
                 if e.available()
                 and (not helius_only or e.helius_native)
                 and (not needs_archive or e.supports_archive)]
        if not order:
            if helius_only:
                raise RpcUnavailableError(
                    "rpc pool: nenhum endpoint Helius disponivel")
            soon = min(self.endpoints, key=lambda e: e.cooldown_until)
            raise RpcUnavailableError(
                "rpc pool: todos em cooldown (proximo: %s em %.0fs)" % (
                    soon.name, max(0.0, soon.cooldown_until - time.monotonic())))
        last: Exception | None = None
        for ep in order:
            ep.tick_day()
            await ep.bucket.acquire()
            t0 = time.monotonic()
            ep.calls_today += 1
            try:
                resp = await client.post(ep.url, json=body, headers=ep.headers)
            except (httpx.TransportError, httpx.TimeoutException) as e:
                last = e
                self._fail(ep, type(e).__name__,
                           min(30 * (ep.fail_streak + 1), 600))
                await self._log(ep, method, None,
                                int((time.monotonic() - t0) * 1000),
                                type(e).__name__, True)
                continue
            ms = int((time.monotonic() - t0) * 1000)
            st = resp.status_code
            if st == 429:
                last = RateLimitedError(f"{ep.name}: 429")
                self._fail(ep, "http_429", min(10 * 2 ** ep.fail_streak, 3600))
            elif st in (401, 402, 403):
                # 403 "archive not in your plan" = limitacao de metodo, nao
                # credito: marca o endpoint e segue para o proximo sem
                # cooldown longo (autoaprendizado para qualquer provedor)
                body_txt = ""
                try:
                    body_txt = resp.text.lower()
                except Exception:
                    pass
                if st == 403 and "archive" in body_txt:
                    ep.supports_archive = False
                    last = RateLimitedError(f"{ep.name}: sem arquivo")
                    self._fail(ep, "no_archive", 30)
                else:
                    last = RateLimitedError(f"{ep.name}: http {st}")
                    self._fail(ep, f"http_{st}", 3600)
            elif st >= 400:
                last = RateLimitedError(f"{ep.name}: http {st}")
                self._fail(ep, f"http_{st}",
                           min(30 * (ep.fail_streak + 1), 600))
            else:
                try:
                    data = resp.json()
                except ValueError:
                    last = ValueError(f"{ep.name}: resposta nao-JSON")
                    self._fail(ep, "bad_json", 30)
                    await self._log(ep, method, st, ms, "bad_json", True)
                    continue
                err = data.get("error") if isinstance(data, dict) else None
                msg = str((err or {}).get("message", "")).lower() if err else ""
                if err and (err.get("code") in (-32005, -32429, 429)
                            or "rate limit" in msg or "too many" in msg
                            or "credit" in msg or "quota" in msg):
                    last = RateLimitedError(f"{ep.name}: {msg[:80]}")
                    self._fail(ep, "rpc_rate_limited",
                               min(10 * 2 ** ep.fail_streak, 3600))
                    await self._log(ep, method, st, ms, "rpc_rate_limited", True)
                    continue
                ep.fail_streak = 0
                ep.last_ok_ms = now_ms()
                await self._log(ep, method, st, ms, None,
                                random.random() < 0.05)
                return data
            await self._log(ep, method, st, ms, f"http_{st}", True)
        raise last if last else RpcUnavailableError("rpc pool: sem endpoints")

    def status(self) -> list[dict]:
        now = time.monotonic()
        first = next((e.name for e in self.endpoints if e.available()), None)
        out = []
        for i, e in enumerate(self.endpoints):
            e.tick_day()
            out.append({
                "name": e.name, "priority": i, "active": e.name == first,
                "available": e.available(),
                "cooldown_s": round(max(0.0, e.cooldown_until - now)),
                "calls_today": e.calls_today, "errors_today": e.errors_today,
                "fail_streak": e.fail_streak, "last_error": e.last_error,
                "last_ok_ms": e.last_ok_ms, "archive": e.supports_archive,
            })
        return out

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()


_POOL: RpcPool | None = None


def get_pool() -> RpcPool:
    """Pool compartilhado por todos os workers (cooldowns valem p/ todos)."""
    global _POOL
    if _POOL is None:
        _POOL = RpcPool(build_endpoints(get_settings()))
    return _POOL


def reset_pool() -> None:
    global _POOL
    _POOL = None


class SolanaRpc(BaseIntegration):
    name = "solana_rpc"
    timeout_s = 20.0

    def __init__(self, client=None, pool: RpcPool | None = None) -> None:
        if pool is not None:
            self.pool = pool
        elif client is not None:
            self.pool = RpcPool(build_endpoints(get_settings()), client)
        else:
            self.pool = get_pool()
        self._ids = itertools.count(1)
        super().__init__(None)

    @property
    def ws_url(self) -> str:
        for e in self.pool.endpoints:
            if e.ws_url and e.available():
                return e.ws_url
        return get_settings().solana_rpc_ws

    async def close(self) -> None:
        return None

    def helius_available(self) -> bool:
        return any(e.helius_native and e.available()
                   for e in self.pool.endpoints)

    async def call(self, method: str, params: list | None = None,
                   helius_only: bool = False) -> object:
        body = {"jsonrpc": "2.0", "id": next(self._ids), "method": method,
                "params": params or []}
        data = await self.pool.request(body, helius_only=helius_only)
        if isinstance(data, dict) and data.get("error"):
            raise RpcError(data["error"])
        return (data or {}).get("result")

    # ---- Consultas basicas ----
    async def get_balance(self, address: str) -> int:
        r = await self.call("getBalance", [address])
        return int((r or {}).get("value", 0))

    async def get_latest_blockhash(self) -> dict:
        return await self.call("getLatestBlockhash", [{"commitment": "confirmed"}])

    async def get_block_height(self) -> int:
        return int(await self.call("getBlockHeight", [{"commitment": "confirmed"}]))

    async def get_slot(self) -> int:
        return int(await self.call("getSlot", [{"commitment": "confirmed"}]))

    async def get_signature_statuses(self, signatures: list[str]) -> list[dict | None]:
        r = await self.call("getSignatureStatuses",
                            [signatures, {"searchTransactionHistory": True}])
        return (r or {}).get("value", [])

    async def get_transaction(self, signature: str) -> dict | None:
        return await self.call("getTransaction", [signature, {
            "encoding": "jsonParsed", "commitment": "confirmed",
            "maxSupportedTransactionVersion": 1,
        }])

    async def get_signatures_for_address(self, address: str, limit: int = 50,
                                         before: str | None = None) -> list[dict]:
        cfg: dict = {"limit": limit, "commitment": "confirmed"}
        if before:
            cfg["before"] = before
        return await self.call("getSignaturesForAddress", [address, cfg]) or []

    async def get_transactions_for_address(
            self, address: str, limit: int = 100,
            pagination_token: str | None = None,
            succeeded_only: bool = True,
            token_accounts: bool = False) -> dict:
        """Helius getTransactionsForAddress (transactionDetails=full).

        Retorna {data: [txs jsonParsed], paginationToken} - cada tx tem o
        mesmo formato do resultado de getTransaction. Custa ~10 creditos por
        100 txs vs 1 credito por getTransaction: ate 10x mais barato em
        paginas cheias. Metodo exclusivo Helius (helius_only=True).
        """
        cfg: dict = {
            "transactionDetails": "full", "sortOrder": "desc",
            "limit": limit, "commitment": "confirmed",
            "encoding": "jsonParsed", "maxSupportedTransactionVersion": 1,
        }
        filters: dict = {}
        if succeeded_only:
            filters["status"] = "succeeded"
        if token_accounts:
            filters["tokenAccounts"] = "balanceChanged"
        if filters:
            cfg["filters"] = filters
        if pagination_token:
            cfg["paginationToken"] = pagination_token
        r = await self.call("getTransactionsForAddress", [address, cfg],
                            helius_only=True)
        return r or {}

    async def get_account_info(self, address: str) -> dict | None:
        r = await self.call("getAccountInfo", [
            address, {"encoding": "jsonParsed", "commitment": "confirmed"}])
        return (r or {}).get("value")

    async def get_token_accounts_by_owner(self, owner: str) -> list[dict]:
        r = await self.call("getTokenAccountsByOwner", [
            owner, {"programId": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"},
            {"encoding": "jsonParsed"},
        ])
        return (r or {}).get("value", [])

    async def simulate_transaction(self, tx_b64: str) -> dict:
        return await self.call("simulateTransaction", [tx_b64, {
            "encoding": "base64", "commitment": "confirmed",
        }])

    # ---- WebSocket: logsSubscribe ----
    async def logs_subscribe(self, mentions: list[str],
                             commitment: str = "confirmed") -> AsyncIterator[dict]:
        """Assina logs mencionando `mentions`. Itera notificacoes.

        Reconecta com backoff. Cada item: {signature, err, logs}.
        """
        delay = 1.0
        while True:
            try:
                async with websockets.connect(self.ws_url, ping_interval=20,
                                              ping_timeout=30, max_queue=1000) as ws:
                    await ws.send(json.dumps({
                        "jsonrpc": "2.0", "id": next(self._ids),
                        "method": "logsSubscribe",
                        "params": [{"mentions": mentions}, {"commitment": commitment}],
                    }))
                    resp = json.loads(await ws.recv())
                    if "error" in resp:
                        raise RpcError(resp["error"])
                    delay = 1.0
                    logger.info("logsSubscribe ativo: %s", mentions[:3])
                    async for raw in ws:
                        msg = json.loads(raw)
                        params = (msg.get("params") or {})
                        result = params.get("result") or {}
                        value = result.get("value") or {}
                        if value.get("signature"):
                            yield value
            except (websockets.WebSocketException, OSError, RpcError) as e:
                logger.warning("logsSubscribe caiu (%s); reconectando em %.0fs", e, delay)
                await asyncio.sleep(delay)
                delay = min(delay * 2, 60)


class RpcError(Exception):
    def __init__(self, error: dict | str) -> None:
        self.error = error
        super().__init__(str(error)[:300])
