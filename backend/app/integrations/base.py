"""Base dos adapters HTTP.

Fornece por integracao:
- Token bucket (rate limit) async
- Cache com TTL
- Retry com backoff exponencial + jitter
- Circuit breaker (abre apos falhas consecutivas, testa meio-aberto)
- Registro em api_events e api_budget
"""

from __future__ import annotations

import asyncio
import logging
import random
import time
from collections import deque
from dataclasses import dataclass, field

import httpx

from ..core.time import now_ms
from ..database import _WRITE_LOCK, session_scope, write_session
from ..models.system import ApiEvent

logger = logging.getLogger(__name__)


class NotConfiguredError(Exception):
    """Integracao sem credencial. Chamador deve tratar como 'indisponivel'."""


class RateLimitedError(Exception):
    pass


@dataclass
class TokenBucket:
    rate: float          # tokens por segundo
    capacity: float
    _tokens: float = field(init=False)
    _last: float = field(init=False, default_factory=time.monotonic)

    def __post_init__(self) -> None:
        self._tokens = self.capacity

    async def acquire(self, n: float = 1.0) -> None:
        while True:
            now = time.monotonic()
            self._tokens = min(self.capacity, self._tokens + (now - self._last) * self.rate)
            self._last = now
            if self._tokens >= n:
                self._tokens -= n
                return
            await asyncio.sleep((n - self._tokens) / self.rate)


class TTLCache:
    def __init__(self) -> None:
        self._store: dict[str, tuple[float, object]] = {}

    def get(self, key: str):
        item = self._store.get(key)
        if item and item[0] > time.monotonic():
            return item[1]
        return None

    def set(self, key: str, value, ttl_s: float) -> None:
        self._store[key] = (time.monotonic() + ttl_s, value)

    def clear(self) -> None:
        self._store.clear()


@dataclass
class CircuitBreaker:
    failure_threshold: int = 5
    cooldown_s: float = 60.0
    _failures: int = 0
    _opened_at: float = 0.0

    @property
    def open(self) -> bool:
        if self._failures < self.failure_threshold:
            return False
        return (time.monotonic() - self._opened_at) < self.cooldown_s

    def record_success(self) -> None:
        self._failures = 0

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._opened_at = time.monotonic()


class CircuitOpenError(Exception):
    pass


_PENDING_EVENTS: deque = deque(maxlen=5000)


def record_api_event(integration: str, endpoint: str, status: int | None,
                     latency_ms: int | None, error: str | None,
                     rate_limit_remaining: int | None = None) -> None:
    """Persiste evento de API. Falha aqui nunca pode derrubar o adapter.

    Chamado de dentro do event loop: nunca espera o lock de escrita. Se outro
    worker o segura, o evento fica em buffer e e gravado na proxima chamada.
    """
    _PENDING_EVENTS.append(dict(
        ts=now_ms(), integration=integration, endpoint=endpoint[:128],
        status_code=status, latency_ms=latency_ms,
        error=error[:512] if error else None,
        rate_limit_remaining=rate_limit_remaining))
    if not _WRITE_LOCK.acquire(blocking=False):
        return
    try:
        with write_session() as s:
            while _PENDING_EVENTS:
                s.add(ApiEvent(**_PENDING_EVENTS.popleft()))
    except Exception:
        logger.debug("falha ao registrar api_event", exc_info=True)
    finally:
        _WRITE_LOCK.release()


class BaseIntegration:
    name = "base"
    base_url = ""
    rate_per_sec = 1.0
    burst = 5.0
    timeout_s = 15.0
    max_retries = 3

    def __init__(self, client: httpx.AsyncClient | None = None) -> None:
        self.bucket = TokenBucket(self.rate_per_sec, self.burst)
        self.cache = TTLCache()
        self.breaker = CircuitBreaker()
        self._client = client

    async def client(self) -> httpx.AsyncClient:
        if self._client is None or self._client.is_closed:
            self._client = httpx.AsyncClient(
                base_url=self.base_url, timeout=self.timeout_s,
                headers=self.default_headers(),
            )
        return self._client

    def default_headers(self) -> dict[str, str]:
        return {}

    async def close(self) -> None:
        if self._client and not self._client.is_closed:
            await self._client.aclose()

    async def get(self, path: str, params: dict | None = None,
                  cache_ttl: float = 0, retries: int | None = None) -> object:
        if self.breaker.open:
            record_api_event(self.name, path, None, None, "circuit_open")
            raise CircuitOpenError(f"{self.name}: circuit breaker aberto")

        cache_key = f"{path}|{sorted((params or {}).items())}"
        if cache_ttl > 0:
            cached = self.cache.get(cache_key)
            if cached is not None:
                return cached

        client = await self.client()
        attempts = (retries if retries is not None else self.max_retries) + 1
        last_err: Exception | None = None

        for attempt in range(attempts):
            await self.bucket.acquire()
            t0 = time.monotonic()
            try:
                resp = await client.get(path, params=params)
                latency = int((time.monotonic() - t0) * 1000)
                rl = resp.headers.get("x-ratelimit-remaining") or resp.headers.get("X-RateLimit-Remaining")
                record_api_event(self.name, path, resp.status_code, latency,
                                 None, int(rl) if rl and str(rl).isdigit() else None)

                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("retry-after", 0) or 0)
                    last_err = RateLimitedError(f"{self.name}: 429")
                    await asyncio.sleep(max(retry_after, 2 ** attempt + random.random()))
                    continue
                if resp.status_code >= 500:
                    last_err = httpx.HTTPStatusError("server error", request=resp.request, response=resp)
                    await asyncio.sleep(2 ** attempt + random.random())
                    continue
                resp.raise_for_status()
                self.breaker.record_success()
                data = resp.json()
                if cache_ttl > 0:
                    self.cache.set(cache_key, data, cache_ttl)
                return data
            except (httpx.TransportError, httpx.TimeoutException) as e:
                last_err = e
                record_api_event(self.name, path, None,
                                 int((time.monotonic() - t0) * 1000), str(e)[:200])
                await asyncio.sleep(2 ** attempt + random.random())

        self.breaker.record_failure()
        raise last_err  # type: ignore[misc]

    async def post(self, path: str, json: dict | None = None,
                   retries: int | None = None) -> object:
        if self.breaker.open:
            raise CircuitOpenError(f"{self.name}: circuit breaker aberto")
        client = await self.client()
        attempts = (retries if retries is not None else self.max_retries) + 1
        last_err: Exception | None = None
        for attempt in range(attempts):
            await self.bucket.acquire()
            t0 = time.monotonic()
            try:
                resp = await client.post(path, json=json)
                latency = int((time.monotonic() - t0) * 1000)
                record_api_event(self.name, path, resp.status_code, latency, None)
                if resp.status_code == 429:
                    last_err = RateLimitedError(f"{self.name}: 429")
                    await asyncio.sleep(2 ** attempt + random.random())
                    continue
                if resp.status_code >= 500:
                    last_err = httpx.HTTPStatusError("server error", request=resp.request, response=resp)
                    await asyncio.sleep(2 ** attempt + random.random())
                    continue
                resp.raise_for_status()
                self.breaker.record_success()
                return resp.json()
            except (httpx.TransportError, httpx.TimeoutException) as e:
                last_err = e
                record_api_event(self.name, path, None, int((time.monotonic() - t0) * 1000), str(e)[:200])
                await asyncio.sleep(2 ** attempt + random.random())
        self.breaker.record_failure()
        raise last_err  # type: ignore[misc]
