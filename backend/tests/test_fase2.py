"""Testes FASE 2: parser de swaps, adapters (MockTransport), limiter, candles."""

import pytest
import httpx

from app.ingestion.swap_parser import parse_swaps
from app.ingestion.programs import WSOL_MINT
from app.integrations.base import CircuitBreaker, TTLCache, TokenBucket
from app.integrations.dexscreener import DexScreenerClient, normalize_pair, pick_primary_pair

WALLET = "Wallet111111111111111111111111111111111111"
POOL = "PoolATA2222222222222222222222222222222222"
MINT = "Mint3333333333333333333333333333333333333"
PUMPSWAP = "pAMMBay6oceH9fJKBRHGP5D4bD4sWpmSwMn52FMfXEA"


def make_tx(buy: bool) -> dict:
    """Transacao jsonParsed sintetica: wallet compra 1000 tokens por 0.5 SOL."""
    tk_pre, tk_post = (0.0, 1000.0) if buy else (1000.0, 0.0)
    pool_pre, pool_post = (5000.0, 4000.0) if buy else (4000.0, 5000.0)
    sol_pre, sol_post = (10e9, 9.5e9 - 5000) if buy else (9.5e9, 10e9 - 5000)
    return {
        "slot": 12345,
        "blockTime": 1_700_000_000,
        "transaction": {
            "signatures": ["sig_test_abc"],
            "message": {
                "accountKeys": [
                    {"pubkey": WALLET, "signer": True, "writable": True},
                    {"pubkey": "WalletATA", "signer": False, "writable": True},
                    {"pubkey": POOL, "signer": False, "writable": True},
                ],
                "instructions": [{"programId": PUMPSWAP, "accounts": [], "data": "x"}],
            },
        },
        "meta": {
            "err": None,
            "fee": 5000,
            "preBalances": [sol_pre, 2e9, 8e9],
            "postBalances": [sol_post, 2e9, 8e9],
            "preTokenBalances": [
                {"accountIndex": 1, "mint": MINT, "owner": WALLET,
                 "uiTokenAmount": {"uiAmount": tk_pre, "decimals": 6, "amount": "0"}},
                {"accountIndex": 2, "mint": MINT, "owner": "PoolOwner",
                 "uiTokenAmount": {"uiAmount": pool_pre, "decimals": 6, "amount": "0"}},
            ],
            "postTokenBalances": [
                {"accountIndex": 1, "mint": MINT, "owner": WALLET,
                 "uiTokenAmount": {"uiAmount": tk_post, "decimals": 6, "amount": "0"}},
                {"accountIndex": 2, "mint": MINT, "owner": "PoolOwner",
                 "uiTokenAmount": {"uiAmount": pool_post, "decimals": 6, "amount": "0"}},
            ],
            "innerInstructions": [],
        },
    }


def test_parse_buy():
    swaps = parse_swaps(make_tx(buy=True))
    assert len(swaps) == 1
    s = swaps[0]
    assert s["side"] == "buy"
    assert s["mint"] == MINT
    assert s["wallet"] == WALLET
    assert s["token_amount"] == 1000.0
    # delta de SOL inclui a fee da tx (0.5 + 0.000005)
    assert abs(s["quote_amount_sol"] - 0.500005) < 1e-6
    assert s["pair_address"] == POOL
    assert s["dex"] == "pumpswap"
    assert s["block_time_ms"] == 1_700_000_000_000


def test_parse_sell():
    swaps = parse_swaps(make_tx(buy=False))
    assert len(swaps) == 1
    assert swaps[0]["side"] == "sell"
    assert swaps[0]["token_amount"] == -1000.0


def test_parse_failed_tx_returns_empty():
    tx = make_tx(buy=True)
    tx["meta"]["err"] = {"InstructionError": [0, "Custom"]}
    assert parse_swaps(tx) == []


def test_transfer_not_swap():
    """Transferencia simples (duas wallets, mesmo sinal do lado do pool) nao vira swap com par."""
    tx = make_tx(buy=True)
    # owner do 'pool' vira a mesma wallet -> vira delta da propria wallet
    for tb in tx["meta"]["preTokenBalances"] + tx["meta"]["postTokenBalances"]:
        if tb["accountIndex"] == 2:
            tb["owner"] = WALLET
    swaps = parse_swaps(tx)
    # os dois deltas se somam: net = 0 para a wallet -> sem swap
    assert swaps == []


# ---------- base.py ----------

def test_ttl_cache():
    c = TTLCache()
    c.set("k", 42, ttl_s=60)
    assert c.get("k") == 42
    c.set("x", 1, ttl_s=-1)
    assert c.get("x") is None


def test_circuit_breaker():
    b = CircuitBreaker(failure_threshold=2, cooldown_s=60)
    assert not b.open
    b.record_failure()
    assert not b.open
    b.record_failure()
    assert b.open
    b.record_success()
    assert not b.open


@pytest.mark.asyncio
async def test_token_bucket():
    import time
    b = TokenBucket(rate=100, capacity=2)
    t0 = time.monotonic()
    await b.acquire()
    await b.acquire()
    await b.acquire()  # terceiro espera refill
    assert time.monotonic() - t0 < 0.5  # rate=100/s -> espera ~10ms


# ---------- DexScreenerClient com MockTransport ----------

FAKE_PAIR = {
    "chainId": "solana", "dexId": "pumpswap", "pairAddress": "Pair111",
    "baseToken": {"address": "MintAAA", "symbol": "AAA", "name": "Token AAA"},
    "quoteToken": {"address": WSOL_MINT, "symbol": "SOL"},
    "priceUsd": "0.00042", "priceNative": "0.0000021",
    "liquidity": {"usd": 25000.0},
    "marketCap": 420000, "fdv": 420000,
    "volume": {"m5": 1500, "h1": 9000, "h6": 40000, "h24": 120000},
    "txns": {"m5": {"buys": 45, "sells": 30}},
    "priceChange": {"m5": 3.2}, "pairCreatedAt": 1_700_000_000_000,
}


def mock_client(handler):
    transport = httpx.MockTransport(handler)
    return DexScreenerClient(client=httpx.AsyncClient(
        transport=transport, base_url="https://api.dexscreener.com"))


@pytest.mark.asyncio
async def test_dexscreener_tokens_batch():
    def handler(request: httpx.Request) -> httpx.Response:
        assert "/tokens/v1/solana/" in request.url.path
        return httpx.Response(200, json=[FAKE_PAIR])

    dex = mock_client(handler)
    pairs = await dex.tokens_batch(["MintAAA"])
    assert len(pairs) == 1
    np = normalize_pair(pairs[0])
    assert np["mint"] == "MintAAA"
    assert np["price_usd"] == 0.00042
    assert np["liquidity_usd"] == 25000.0
    assert np["buys_m5"] == 45
    await dex.close()


@pytest.mark.asyncio
async def test_dexscreener_discovery_filters_solana():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[
            {"chainId": "solana", "tokenAddress": "MintAAA"},
            {"chainId": "ethereum", "tokenAddress": "0xIGNORED"},
        ])

    dex = mock_client(handler)
    profiles = await dex.latest_profiles()
    assert [p["tokenAddress"] for p in profiles] == ["MintAAA"]
    await dex.close()


@pytest.mark.asyncio
async def test_dexscreener_retry_on_429():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) < 2:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(200, json=[FAKE_PAIR])

    dex = mock_client(handler)
    pairs = await dex.tokens_batch(["MintAAA"], )
    assert len(pairs) == 1
    assert len(calls) == 2
    await dex.close()


def test_pick_primary_pair():
    small = {**FAKE_PAIR, "pairAddress": "Small", "liquidity": {"usd": 100}}
    big = {**FAKE_PAIR, "pairAddress": "Big", "liquidity": {"usd": 99999}}
    assert pick_primary_pair([small, big], "MintAAA")["pairAddress"] == "Big"
