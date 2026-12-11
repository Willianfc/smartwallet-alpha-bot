"""Failover do pool de RPC: 429, credito esgotado, rede, erro de aplicacao."""

import asyncio

import httpx
import pytest

from app.integrations.solana_rpc import (
    RpcEndpoint, RpcError, RpcPool, RpcUnavailableError, SolanaRpc,
    build_endpoints,
)


def _pool(handler, names=("a", "b", "c")):
    eps = [RpcEndpoint(n, f"https://{n}.test/", rate=1000, burst=1000)
           for n in names]
    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return RpcPool(eps, client)


def _ok(result=1):
    return httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": result})


def _run(coro):
    return asyncio.run(coro)


BODY = {"jsonrpc": "2.0", "id": 1, "method": "getSlot", "params": []}


def test_uses_first_endpoint_when_healthy():
    hits = []

    def h(req):
        hits.append(req.url.host)
        return _ok(7)

    pool = _pool(h)
    assert _run(pool.request(BODY))["result"] == 7
    assert hits == ["a.test"]


def test_429_fails_over_and_cools_down():
    hits = []

    def h(req):
        hits.append(req.url.host)
        return httpx.Response(429) if req.url.host == "a.test" else _ok(9)

    pool = _pool(h)
    assert _run(pool.request(BODY))["result"] == 9
    assert hits == ["a.test", "b.test"]
    st = {e["name"]: e for e in pool.status()}
    assert st["a"]["available"] is False and st["a"]["last_error"] == "http_429"
    assert st["b"]["active"] is True
    # proxima chamada nem tenta o 'a' (em cooldown)
    hits.clear()
    _run(pool.request(BODY))
    assert hits == ["b.test"]


def test_credit_exhausted_403_long_cooldown():
    def h(req):
        return httpx.Response(403) if req.url.host == "a.test" else _ok()

    pool = _pool(h)
    _run(pool.request(BODY))
    a = next(e for e in pool.status() if e["name"] == "a")
    assert a["cooldown_s"] > 3000


def test_json_rpc_rate_limit_error_fails_over():
    def h(req):
        if req.url.host == "a.test":
            return httpx.Response(200, json={"error": {
                "code": -32005, "message": "Rate limit exceeded"}})
        return _ok(3)

    assert _run(_pool(h).request(BODY))["result"] == 3


def test_application_error_does_not_fail_over():
    hits = []

    def h(req):
        hits.append(req.url.host)
        return httpx.Response(200, json={"error": {
            "code": -32602, "message": "Invalid param"}})

    pool = _pool(h)
    data = _run(pool.request(BODY))
    assert data["error"]["code"] == -32602
    assert hits == ["a.test"]            # erro do chamador, nao do provedor
    rpc = SolanaRpc(pool=pool)
    with pytest.raises(RpcError):
        _run(rpc.call("getSlot"))


def test_transport_error_fails_over():
    def h(req):
        if req.url.host == "a.test":
            raise httpx.ConnectError("boom")
        return _ok(5)

    assert _run(_pool(h).request(BODY))["result"] == 5


def test_all_down_raises_then_circuit_open():
    pool = _pool(lambda req: httpx.Response(429))
    with pytest.raises(Exception):
        _run(pool.request(BODY))
    with pytest.raises(RpcUnavailableError):
        _run(pool.request(BODY))          # todos em cooldown: falha rapido


def test_success_resets_streak():
    state = {"n": 0}

    def h(req):
        state["n"] += 1
        return httpx.Response(429) if state["n"] == 1 else _ok()

    pool = _pool(h, names=("a",))
    with pytest.raises(Exception):
        _run(pool.request(BODY))
    pool.endpoints[0].cooldown_until = 0.0
    _run(pool.request(BODY))
    assert pool.endpoints[0].fail_streak == 0


def test_build_endpoints_order_and_only_configured():
    class S:
        helius_api_key = "hk"
        alchemy_api_key = ""
        tatum_api_key = "tk"
        chainstack_token = "mt_x"
        getblock_url = ""
        solana_rpc_http = "https://pub.test"
        solana_rpc_ws = "wss://pub.test"
        solana_rpc_order = "chainstack,helius,getblock,tatum,public"

    eps = build_endpoints(S)
    assert [e.name for e in eps] == ["chainstack", "helius", "tatum", "public"]
    assert eps[2].headers == {"x-api-key": "tk"}
    assert eps[0].helius_native is False and eps[1].helius_native is True
    S.getblock_url = "https://shared.eu-central-1.getblock.io/tok123/"
    assert "getblock" in [e.name for e in build_endpoints(S)]
    S.solana_rpc_order = "bogus"
    assert [e.name for e in build_endpoints(S)] == ["public"]


def test_status_never_exposes_url_or_key():
    pool = _pool(lambda r: _ok())
    blob = str(pool.status())
    assert "https://" not in blob and "api-key" not in blob


def test_helius_only_uses_native_endpoint():
    hits = []

    def h(req):
        hits.append(req.url.host)
        return _ok({"data": [], "paginationToken": None})

    eps = [
        RpcEndpoint("helius", "https://h.test/", rate=1000, burst=1000,
                    helius_native=True),
        RpcEndpoint("other", "https://o.test/", rate=1000, burst=1000),
    ]
    pool = RpcPool(eps, httpx.AsyncClient(
        transport=httpx.MockTransport(h)))
    body = {"jsonrpc": "2.0", "id": 1,
            "method": "getTransactionsForAddress", "params": ["X", {}]}
    _run(pool.request(body, helius_only=True))
    assert hits == ["h.test"]


def test_helius_only_raises_when_native_cooling():
    eps = [
        RpcEndpoint("helius", "https://h.test/", rate=1000, burst=1000,
                    helius_native=True),
        RpcEndpoint("other", "https://o.test/", rate=1000, burst=1000),
    ]
    eps[0].cooldown_until = 10**12  # cooldown longo
    pool = RpcPool(eps, httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: _ok())))
    body = {"jsonrpc": "2.0", "id": 1,
            "method": "getTransactionsForAddress", "params": ["X", {}]}
    with pytest.raises(RpcUnavailableError):
        _run(pool.request(body, helius_only=True))
    # caminho normal continua pelo 'other'
    assert _run(pool.request(
        {"jsonrpc": "2.0", "id": 2, "method": "getSlot", "params": []})
    )["result"]


def test_archive_method_skips_endpoint_sem_arquivo():
    hits = []

    def h(req):
        hits.append(req.url.host)
        return _ok({"value": []})

    eps = [
        RpcEndpoint("noarch", "https://n.test/", rate=1000, burst=1000,
                    supports_archive=False),
        RpcEndpoint("arch", "https://a.test/", rate=1000, burst=1000),
    ]
    pool = RpcPool(eps, httpx.AsyncClient(
        transport=httpx.MockTransport(h)))
    body = {"jsonrpc": "2.0", "id": 1, "method": "getSignaturesForAddress",
            "params": ["X", {"limit": 5}]}
    _run(pool.request(body))
    assert hits == ["a.test"]          # pulou o sem-arquivo
    # metodo nao-arquivo usa o primeiro normalmente
    hits.clear()
    _run(pool.request({"jsonrpc": "2.0", "id": 2, "method": "getSlot",
                       "params": []}))
    assert hits == ["n.test"]


def test_403_archive_aprende_limitacao_e_segue():
    hits = []

    def h(req):
        hits.append(req.url.host)
        if req.url.host == "a.test":
            return httpx.Response(403, json={"error": {
                "code": -32002,
                "message": "Archive requests are not available on your plan"}})
        return _ok({"value": []})

    eps = [RpcEndpoint("a", "https://a.test/", rate=1000, burst=1000),
           RpcEndpoint("b", "https://b.test/", rate=1000, burst=1000)]
    pool = RpcPool(eps, httpx.AsyncClient(
        transport=httpx.MockTransport(h)))
    body = {"jsonrpc": "2.0", "id": 1, "method": "getSignaturesForAddress",
            "params": ["X", {"limit": 5}]}
    _run(pool.request(body))
    assert hits == ["a.test", "b.test"]
    assert pool.endpoints[0].supports_archive is False
    # proxima chamada archive nem tenta o 'a'
    hits.clear()
    _run(pool.request(body))
    assert hits == ["b.test"]


def test_gta_method_via_solana_rpc():
    captured = {}

    def h(req):
        captured["body"] = req.read().decode()
        return _ok({"data": [{"signature": "s1"}], "paginationToken": "t:1"})

    eps = [RpcEndpoint("helius", "https://h.test/", rate=1000, burst=1000,
                       helius_native=True)]
    rpc = SolanaRpc(pool=RpcPool(eps, httpx.AsyncClient(
        transport=httpx.MockTransport(h))))
    assert rpc.helius_available()
    r = _run(rpc.get_transactions_for_address(
        "ADDR", limit=50, pagination_token="t:0"))
    assert r["data"][0]["signature"] == "s1"
    assert "getTransactionsForAddress" in captured["body"]
    assert '"full"' in captured["body"]
    assert "t:0" in captured["body"]
