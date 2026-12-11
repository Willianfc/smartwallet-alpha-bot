"""Testes FASE 3: ciclos de posicao, metricas, score, timing, grafo, API."""

import pytest

from app.wallet_engine.positions import reconstruct_cycles
from app.wallet_engine.metrics import compute_metrics, winsorize
from app.wallet_engine.score import trader_score, score_to_percentile
from app.wallet_engine.graph import n_eff
from app.wallet_engine.metrics import WalletMetrics

W = "Wtest3333333333333333333333333333333333333"
MINT_A = "MintA333333333333333333333333333333333333"


def _t(ts, side, token_amt, sol_amt):
    return {"ts": ts, "side": side, "token_amount": token_amt,
            "sol_amount": sol_amt}


# ---------- Ciclos de posicao ----------

def test_cycle_simple_buy_sell():
    """Buy 1000 @0.5 SOL, sell 1000 @0.8 SOL -> pnl +0.3, ciclo fechado."""
    cycles = reconstruct_cycles([
        _t(1000, "buy", 1000.0, -0.5),
        _t(2000, "sell", -1000.0, 0.8),
    ], mint=MINT_A)
    assert len(cycles) == 1
    c = cycles[0]
    assert c.closed is True
    assert c.cost_basis_known is True
    assert c.realized_pnl_sol == pytest.approx(0.3, abs=1e-9)
    assert c.holding_ms == 1000


def test_cycle_partial_sells_weighted_avg():
    """Buy 1000 @0.5, vende 500 @0.4, depois 500 @0.6.
    avg cost 0.0005/tok: pnl = (0.4-0.25) + (0.6-0.25) = 0.5."""
    cycles = reconstruct_cycles([
        _t(1000, "buy", 1000.0, -0.5),
        _t(2000, "sell", -500.0, 0.4),
        _t(3000, "sell", -500.0, 0.6),
    ], mint=MINT_A)
    assert len(cycles) == 1 and cycles[0].closed
    assert cycles[0].realized_pnl_sol == pytest.approx(0.5, abs=1e-9)


def test_cycle_open_position():
    """Sobra inventario -> ciclo aberto, pnl parcial."""
    cycles = reconstruct_cycles([
        _t(1000, "buy", 1000.0, -0.5),
        _t(2000, "sell", -400.0, 0.4),
    ], mint=MINT_A)
    assert len(cycles) == 1
    c = cycles[0]
    assert c.closed is False
    # 400 vendidos a avg 0.0005 -> realizado = 0.4 - 0.2 = 0.2
    assert c.realized_pnl_sol == pytest.approx(0.2, abs=1e-9)


def test_cycle_sell_first_unknown_basis():
    """Sell sem buy previo (airdrop/transfer) -> basis desconhecido, pnl None."""
    cycles = reconstruct_cycles([
        _t(1000, "sell", -500.0, 0.5),
        _t(2000, "sell", -500.0, 0.5),
    ], mint=MINT_A)
    c = cycles[0]
    assert c.cost_basis_known is False
    assert c.realized_pnl_sol is None


def test_two_cycles_same_mint():
    """Fecha e reabre -> dois ciclos independentes."""
    cycles = reconstruct_cycles([
        _t(1000, "buy", 100.0, -0.1),
        _t(2000, "sell", -100.0, 0.15),
        _t(3000, "buy", 200.0, -0.4),
        _t(4000, "sell", -200.0, 0.5),
    ], mint=MINT_A)
    assert len(cycles) == 2
    assert all(c.closed for c in cycles)
    assert cycles[0].realized_pnl_sol == pytest.approx(0.05, abs=1e-9)
    assert cycles[1].realized_pnl_sol == pytest.approx(0.1, abs=1e-9)


# ---------- Metricas ----------

def _mk_cycles(pnls, holding=1000):
    class C:
        def __init__(self, i, p):
            self.closed = True
            self.cost_basis_known = True
            self.realized_pnl_sol = p
            self.spent_sol = 1.0
            self.proceeds_sol = 1.0 + p
            self.holding_ms = holding
            self.closed_ms = 10_000_000_000 + i * 86_400_000
    return [C(i, p) for i, p in enumerate(pnls)]


def test_metrics_winrate_expectancy():
    m = compute_metrics(_mk_cycles([0.1, 0.2, -0.05, 0.3, -0.1, 0.15, 0.05]))
    assert m.n_cycles == 7
    assert m.n_wins == 5
    assert m.win_rate_lcb is not None and 0 < m.win_rate_lcb < 5 / 7 + 0.2
    assert m.expectancy_lcb_sol is not None
    assert m.profit_factor == pytest.approx(0.8 / 0.15, abs=1e-6)
    assert m.roi == pytest.approx(0.65 / 7, abs=1e-9)


def test_metrics_few_cycles_no_expectancy():
    m = compute_metrics(_mk_cycles([0.1, -0.05]))
    assert m.n_cycles == 2
    assert m.expectancy_lcb_sol is None  # < 3 observacoes


def test_metrics_drawdown():
    # equity: 0.5, 0.3, 0.1 -> dd 0.4 do pico 0.5
    m = compute_metrics(_mk_cycles([0.5, -0.2, -0.2]))
    assert m.max_drawdown_pct == pytest.approx(0.8, abs=1e-9)


def test_winsorize():
    import numpy as np
    x = np.array([0.01] * 20 + [100.0])
    w = winsorize(x)
    assert w.max() < 100.0


# ---------- Trader Score ----------

def test_score_insufficient_sample():
    m = compute_metrics(_mk_cycles([0.1, -0.05]))
    assert trader_score(m) is None


def test_score_concentration_penalty():
    """Um trade gigante nao carrega o score."""
    # 1 win enorme + muitos pequenos -> top1_share > 0.5
    pnls = [10.0] + [0.01] * 25 + [-0.005] * 10
    m = compute_metrics(_mk_cycles(pnls))
    s = trader_score(m)
    assert s is not None and m.top1_share > 0.5
    # sem penalidade seria > 60; com x0.5 fica bem menor
    pnls2 = [0.35] * 26 + [-0.005] * 10
    m2 = compute_metrics(_mk_cycles(pnls2))
    s2 = trader_score(m2)
    assert s < s2


def test_score_small_sample_scaling():
    """5-19 ciclos -> score escalado por n/20."""
    m5 = compute_metrics(_mk_cycles([0.1] * 5))
    m20 = compute_metrics(_mk_cycles([0.1] * 20))
    s5, s20 = trader_score(m5), trader_score(m20)
    assert s5 is not None and s20 is not None
    assert s5 < s20


def test_percentile():
    p = score_to_percentile([10.0, 20.0, 30.0])
    assert p[30.0] == 100.0
    assert p[10.0] == pytest.approx(33.33, abs=0.1)


# ---------- Grafo / N_eff ----------

def test_n_eff():
    assert n_eff(1) == 1.0
    assert n_eff(2, rho=1.0) == 1.0      # totalmente correlacionadas
    assert n_eff(4, rho=0.0) == 4.0      # independentes
    assert 1 < n_eff(4, rho=0.3) < 4


# ---------- Integracao com banco ----------

@pytest.fixture()
def db():
    from app.database import apply_migrations
    apply_migrations()
    yield


def _seed_db(db_session_func):
    """Semeia wallet + token + swaps + candles para testes de timing/discovery."""
    from app.core.time import now_ms
    from app.models.token import DexSwap, Token, TokenCandle, TokenSnapshot
    from app.models.wallet import SmartWalletEvent, Wallet

    now = now_ms()
    with db_session_func() as s:
        if s.query(DexSwap).filter_by(signature="sig_disc_1").first():
            return  # ja semeado
        tok = s.query(Token).filter_by(mint=MINT_A).one_or_none()
        if tok is None:
            tok = Token(mint=MINT_A, symbol="TST", name="Test",
                        first_seen_ms=now, status="active")
            s.add(tok)
            s.commit()
        # candles 1m: plano 1.0 -> dip 0.8 (i=20..24) -> sobe ate ~3.0
        base = now - 120 * 60_000
        for i in range(120):
            if i < 20:
                px = 1.0
            elif i < 25:
                px = 0.8
            else:
                px = 0.8 + (i - 25) * ((3.0 - 0.8) / 95)
            s.add(TokenCandle(token_id=tok.id, timeframe="1m",
                              ts=base + i * 60_000, open=px, high=px * 1.01,
                              low=px * 0.99, close=px, volume_usd=1000,
                              trades=5, buys=3, sells=2))
        # snapshots (fonte de preco da descoberta): 1.0 nos buys, 2.5 depois
        for off, px in ((10, 1.0), (15, 1.0), (25, 2.5)):
            s.add(TokenSnapshot(token_id=tok.id, ts=base + off * 60_000,
                                source="test", price_usd=px))
        # swap de buy da wallet no minuto 10 (preco ~1.0, antes da explosao)
        s.add(DexSwap(signature="sig_disc_1", ix_index=0,
                      block_time_ms=base + 10 * 60_000, mint=MINT_A,
                      token_amount=1000.0, quote_amount_sol=-0.5,
                      side="buy", wallet=W))
        # segundo buy vencedor para virar candidata
        s.add(DexSwap(signature="sig_disc_2", ix_index=0,
                      block_time_ms=base + 15 * 60_000, mint=MINT_A,
                      token_amount=500.0, quote_amount_sol=-0.25,
                      side="buy", wallet=W))
        # swap posterior a 2x o preco (outra wallet) -> torna os buys 'vencedores'
        s.add(DexSwap(signature="sig_disc_3", ix_index=0,
                      block_time_ms=base + 20 * 60_000, mint=MINT_A,
                      token_amount=100.0, quote_amount_sol=-0.11,
                      side="buy", wallet="OtherWallet44444444444444444444444"))
        w = s.query(Wallet).filter_by(address=W).one_or_none()
        if w is None:
            w = Wallet(address=W, source="manual", status="observed",
                       first_seen_ms=now)
            s.add(w)
            s.commit()
        w = s.query(Wallet).filter_by(address=W).one()
        s.add(SmartWalletEvent(wallet_id=w.id, mint=MINT_A,
                               ts=base + 22 * 60_000, event_type="buy",
                               signature="sig_disc_1", token_amount=1000.0))
        s.commit()


def test_discovery_from_swaps(db):
    from app.database import session_scope
    from app.wallet_engine.discovery import discover_from_swaps
    _seed_db(session_scope)
    stats = discover_from_swaps(lookback_ms=30 * 86_400_000)
    assert stats["buys_scanned"] >= 2
    # wallet com 2 buys vencedores vira candidata (ja existe -> new_wallets 0)
    assert stats["candidates"] >= 1


def test_timing_event_rebuild(db):
    from app.database import session_scope
    from app.models.wallet import WalletTimingEvent
    from app.wallet_engine.timing import rebuild_timing_events, wallet_timing_score
    _seed_db(session_scope)
    with session_scope() as s:
        # timing ja computado em run anterior -> nao reprocessa; limpa p/ teste
        s.query(WalletTimingEvent).filter_by(mint=MINT_A).delete()
        s.commit()
    stats = rebuild_timing_events()
    assert stats["timed"] >= 1
    with session_scope() as s:
        ev = s.query(WalletTimingEvent).filter_by(mint=MINT_A).first()
        assert ev is not None
        assert ev.price_at_buy == pytest.approx(0.8, abs=0.02)
        assert ev.mfe is not None and ev.mfe > 1.0      # subiu ~2x
        assert ev.timing_lambda is not None and ev.timing_lambda > 0.5
        assert ev.prices_after.get("30m") is not None


def test_positions_and_labels_persist(db):
    from app.database import session_scope
    from app.models.wallet import WalletPosition, WalletTrade
    from app.wallet_engine.backfill import persist_wallet_swaps
    from app.wallet_engine.positions import rebuild_positions

    _seed_db(session_scope)
    with session_scope() as s:
        from app.models.wallet import Wallet
        w = s.query(Wallet).filter_by(address=W).one()
        wid = w.id

    swaps = [
        {"signature": "sigA", "ix_index": 0, "block_time_ms": 1_000,
         "mint": MINT_A, "side": "buy", "token_amount": 100.0,
         "quote_amount_sol": 0.1, "wallet": W, "fee_lamports": 5000},
        {"signature": "sigB", "ix_index": 0, "block_time_ms": 2_000,
         "mint": MINT_A, "side": "sell", "token_amount": -100.0,
         "quote_amount_sol": 0.15, "wallet": W, "fee_lamports": 5000},
    ]
    # swaps de run anterior ja persistidos -> remove p/ o teste ser deterministico
    with session_scope() as s:
        s.query(WalletTrade).filter(
            WalletTrade.signature.in_(["sigA", "sigB"])).delete(
            synchronize_session=False)
        s.commit()
    n = persist_wallet_swaps(wid, swaps)
    assert n == 2
    n2 = persist_wallet_swaps(wid, swaps)  # idempotente
    assert n2 == 0

    stats = rebuild_positions(wid)
    assert stats["closed"] >= 1
    with session_scope() as s:
        pos = s.query(WalletPosition).filter_by(
            wallet_id=wid, mint=MINT_A).first()
        assert pos is not None
        assert pos.realized_pnl_sol == pytest.approx(0.05, abs=1e-9)


def test_wallet_api(client, db):
    _seed_db_client(client)
    r = client.get("/api/wallets")
    assert r.status_code == 200
    addrs = [i["address"] for i in r.json()["items"]]
    assert W in addrs

    r = client.get(f"/api/wallets/{W}")
    assert r.status_code == 200
    body = r.json()
    assert body["wallet"]["address"] == W

    r = client.get("/api/wallets/inexistente")
    assert r.status_code == 404

    # write sem token -> 401
    r = client.post(f"/api/wallets/{W}/watch")
    assert r.status_code == 401
    r = client.post(f"/api/wallets/{W}/watch",
                    headers={"X-API-Token": "test-token"})
    assert r.status_code == 200
    assert r.json()["status"] in ("watch", "qualified")

    r = client.get("/api/wallets/ranking?scope=overall")
    assert r.status_code == 200
    assert "items" in r.json()

    r = client.get("/api/wallets/clusters")
    assert r.status_code == 200


def _seed_db_client(client):
    """Usa a mesma DB do app de teste via session_scope."""
    from app.database import session_scope
    _seed_db(session_scope)
