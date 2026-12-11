"""Testes FASE 4: features, coin score, seguranca, match, risk, paper."""

import pytest

from app.coin_engine.score import coin_score
from app.match_engine.engine import n_eff_of

MINT_B = "MintB4444444444444444444444444444444444444"
W_OK = "Wok55555555555555555555555555555555555555"


# ---------- Coin Score (funcao pura) ----------

def test_coin_score_none_without_data():
    assert coin_score({"liquidity_usd": None, "price_usd": None}) is None


def test_coin_score_zero_low_liquidity():
    assert coin_score({"liquidity_usd": 100, "price_usd": 1.0}) == 0.0


def test_coin_score_good_token():
    s = coin_score({
        "price_usd": 0.001, "liquidity_usd": 100_000, "mcap_usd": 1e6,
        "volume_h1": 60_000, "buy_sell_ratio_m5": 2.0, "age_hours": 48,
        "ret_30m": 0.25, "snapshot_age_ms": 10_000,
    })
    assert s is not None and s > 55


def test_coin_score_stale_penalty():
    f = {"price_usd": 0.001, "liquidity_usd": 100_000, "volume_h1": 60_000,
         "buy_sell_ratio_m5": 2.0, "age_hours": 48, "ret_30m": 0.25}
    fresh = coin_score({**f, "snapshot_age_ms": 10_000})
    stale = coin_score({**f, "snapshot_age_ms": 600_000})
    assert stale < fresh * 0.5


# ---------- n_eff ----------

def test_n_eff_clusters_count_as_one():
    indep = {1: {"cluster_id": 10, "n_eff": 1.5},
             2: {"cluster_id": 10, "n_eff": 1.5}}
    assert n_eff_of([1, 2], indep) == 1.0          # 1 cluster = 1 confirmação
    assert n_eff_of([1, 2, 3], indep) == 2.0       # cluster + solo


# ---------- Seguranca (mock RPC) ----------

class FakeRpc:
    def __init__(self, account):
        self.account = account
    async def get_account_info(self, mint):
        return self.account


def _mint_account(mint_auth=None, freeze=None, extensions=None):
    parsed = {"type": "mint", "info": {
        "mintAuthority": mint_auth, "freezeAuthority": freeze,
        "supply": "1000", "decimals": 6, "isInitialized": True}}
    if extensions:
        parsed["extensions"] = extensions
    return {"owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
            "data": {"parsed": parsed}}


@pytest.fixture()
def db():
    from app.database import apply_migrations
    apply_migrations()
    yield


def _token(db_session_func, mint=MINT_B):
    from app.core.time import now_ms
    from app.models.token import Token
    with db_session_func() as s:
        t = s.query(Token).filter_by(mint=mint).one_or_none()
        if not t:
            t = Token(mint=mint, symbol="B", first_seen_ms=now_ms())
            s.add(t); s.commit()
        return s.query(Token).filter_by(mint=mint).one().id


def test_security_freeze_veto(db):
    from app.coin_engine.security import run_checks, vetoed
    from app.database import session_scope
    tid = _token(session_scope)
    rpc = FakeRpc(_mint_account(freeze="Auth111"))
    import asyncio
    with session_scope() as s:
        asyncio.run(run_checks(rpc, s, tid))
    with session_scope() as s:
        v = vetoed(s, tid)
    assert "freeze_authority_revoked" in v


def test_security_transfer_fee_veto(db):
    from app.coin_engine.security import run_checks, vetoed
    from app.database import session_scope
    MINT_C = "MintC5555555555555555555555555555555555555"
    tid = _token(session_scope, mint=MINT_C)
    acc = _mint_account(extensions=[{
        "extension": "transferFeeConfig",
        "state": {"newerTransferFee": {"transferFeeBasisPoints": 500}}}])
    acc["owner"] = "TokenzQdBNtLwD4M3uBEwF6P"  # token-2022
    rpc = FakeRpc(acc)
    import asyncio
    with session_scope() as s:
        asyncio.run(run_checks(rpc, s, tid))
    with session_scope() as s:
        v = vetoed(s, tid)
    assert "transfer_fee_zero" in v


def test_security_clean_mint(db):
    from app.coin_engine.security import run_checks, vetoed
    from app.database import session_scope
    MINT_D = "MintD6666666666666666666666666666666666666"
    tid = _token(session_scope, mint=MINT_D)
    rpc = FakeRpc(_mint_account())  # tudo revogado
    import asyncio
    with session_scope() as s:
        asyncio.run(run_checks(rpc, s, tid))
    with session_scope() as s:
        assert vetoed(s, tid) == []


# ---------- Risk ----------

def test_risk_max_positions(db):
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.execution import Position
    from app.risk.risk import check_entry

    with session_scope() as s:
        # enche slots (default max_open_positions=2)
        for i in range(2):
            s.add(Position(mode="paper", mint=f"m{i}", opened_ms=now_ms(),
                           qty_open=1, cost_usd=2, state="open"))
        s.commit()
        vetoes = check_entry(s, MINT_B, snapshot_age_ms=1000)
        assert "max_open_positions" in vetoes


def test_risk_daily_loss(db):
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.execution import Position
    from app.risk.risk import check_entry

    with session_scope() as s:
        s.add(Position(mode="paper", mint="ml", opened_ms=now_ms() - 1000,
                       closed_ms=now_ms(), qty_open=1, cost_usd=2,
                       state="closed", realized_pnl_usd=-2.5))
        s.commit()
        vetoes = check_entry(s, MINT_B, snapshot_age_ms=1000)
        assert "max_daily_loss" in vetoes


def test_risk_stale_data(db):
    from app.database import session_scope
    from app.risk.risk import check_entry
    with session_scope() as s:
        vetoes = check_entry(s, MINT_B, snapshot_age_ms=999_000)
        assert "stale_market_data" in vetoes


# ---------- Match Engine ----------

def _seed_match_scenario(qualified: bool):
    """Token com liquidez boa + wallet com/sem score + buy event."""
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.execution import Position
    from app.models.token import Token, TokenCandle, TokenSnapshot
    from app.models.wallet import (SmartWalletEvent, Wallet,
                                   WalletRanking, WalletTrade)
    now = now_ms()
    with session_scope() as s:
        # limpa estado herdado de outros testes/runs (DB de teste persiste)
        for p in s.query(Position).filter_by(state="open"):
            p.state = "closed"
            p.closed_ms = now - 2 * 86_400_000
            p.realized_pnl_usd = 0.0
        # PnL acumulado de runs anteriores dispara max_weekly_loss/drawdown/
        # consecutive_losses: zera para o teste medir so os gates de match
        for p in s.query(Position).filter_by(state="closed"):
            p.realized_pnl_usd = 0.0
            p.closed_ms = now - 2 * 86_400_000
        from app.models.execution import Trade
        for tr in s.query(Trade).filter(Trade.ts >= now - 86_400_000):
            tr.ts = now - 2 * 86_400_000  # fora do max_trades_per_day
        from app.models.ml import ModelVersion
        for mv in s.query(ModelVersion).filter_by(status="approved"):
            mv.status = "candidate"  # sem modelo -> ev_not_estimated (nao bloqueia)
        # match confirmado em run anterior (<30min) dispara match_cooldown
        from app.models.signal import Match as _M
        for m in s.query(_M).filter_by(mint=MINT_B, state="match_confirmed"):
            m.ts = now - 2 * 86_400_000
        s.commit()
        t = s.query(Token).filter_by(mint=MINT_B).one_or_none()
        if not t:
            t = Token(mint=MINT_B, symbol="B", first_seen_ms=now,
                      status="active")
            s.add(t); s.commit()
            t = s.query(Token).filter_by(mint=MINT_B).one()
        t.chain_created_ms = now - 100 * 3600_000  # 100h de idade
        # candles: +40% nos ultimos 30min (momentum real)
        base = now - 60 * 60_000
        for i in range(60):
            px = 0.01 if i < 30 else 0.01 * (1 + (i - 29) * 0.013)
            s.add(TokenCandle(token_id=t.id, timeframe="1m",
                              ts=base + i * 60_000, open=px, high=px * 1.01,
                              low=px * 0.99, close=px))
            # momentum vem da serie de snapshots (fonte unica de preco)
            s.add(TokenSnapshot(token_id=t.id, ts=base + i * 60_000,
                                source="dexscreener", price_usd=px))
        # snapshot fresco e liquido
        s.add(TokenSnapshot(token_id=t.id, ts=now, source="dexscreener",
                            price_usd=0.014, liquidity_usd=400_000,
                            mcap_usd=5e6, volume_h1=200_000,
                            buys_m5=30, sells_m5=10))
        w = s.query(Wallet).filter_by(address=W_OK).one_or_none()
        if not w:
            w = Wallet(address=W_OK, source="manual", status="watch",
                       first_seen_ms=now)
            s.add(w); s.commit()
            w = s.query(Wallet).filter_by(address=W_OK).one()
        # rankings residuais de runs anteriores nao podem vazar entre testes
        s.query(WalletRanking).filter_by(wallet_id=w.id).delete()
        if qualified:
            s.add(WalletRanking(wallet_id=w.id, ts=now, scope="overall",
                                rank=1, score=90.0, metrics={}))
            # 2a wallet qualificada -> n_eff >= 2
            w2 = s.query(Wallet).filter_by(
                address="Wok666666666666666666666666666666666666666").one_or_none()
            if not w2:
                w2 = Wallet(address="Wok666666666666666666666666666666666666666",
                            source="manual", status="watch", first_seen_ms=now)
                s.add(w2); s.commit()
            s.add(WalletRanking(wallet_id=w2.id, ts=now, scope="overall",
                                rank=2, score=85.0, metrics={}))
            s.add(SmartWalletEvent(wallet_id=w2.id, mint=MINT_B, ts=now,
                                   event_type="buy", signature="sigy"))
        ev = SmartWalletEvent(wallet_id=w.id, mint=MINT_B, ts=now,
                              event_type="buy", signature="sigx")
        s.add(ev); s.commit()
        return ev.id


def test_match_rejects_unqualified_wallet(db):
    import asyncio
    from app.database import session_scope
    from app.match_engine.engine import evaluate_pending_events
    from app.models.signal import Match

    _seed_match_scenario(qualified=False)
    stats = asyncio.run(evaluate_pending_events(rpc=None))
    assert stats["rejected"] >= 1
    with session_scope() as s:
        m = s.query(Match).filter_by(mint=MINT_B).order_by(
            Match.id.desc()).first()
        assert m.state == "entry_rejected"
        assert "no_qualified_wallet" in m.reasons["rejections"]


def test_match_confirms_qualified(db):
    import asyncio
    from app.database import session_scope
    from app.match_engine.engine import evaluate_pending_events
    from app.models.signal import Match, Signal
    from app.models.token import TokenSecurityCheck
    from app.models.token import Token

    _seed_match_scenario(qualified=True)
    # pre-seeda security checks limpas para nao depender de RPC
    with session_scope() as s:
        tid = s.query(Token.id).filter_by(mint=MINT_B).scalar()
        from app.core.time import now_ms
        s.add(TokenSecurityCheck(token_id=tid, ts=now_ms(),
              source="internal", check_name="freeze_authority_revoked",
              passed=True, severity="info"))
        s.commit()
    stats = asyncio.run(evaluate_pending_events(rpc=None))
    assert stats["confirmed"] >= 1
    with session_scope() as s:
        m = s.query(Match).filter_by(mint=MINT_B).order_by(
            Match.id.desc()).first()
        assert m.state == "match_confirmed"
        assert m.n_eff >= 1
        sig = s.query(Signal).filter_by(match_id=m.id).first()
        assert sig.action == "enter" and sig.state == "approved_paper"


# ---------- Paper trading ----------

def test_paper_open_and_tp_close(db):
    from app.core.time import now_ms
    from app.database import session_scope
    from app.execution.paper import (execute_approved_signals,
                                     paper_monitor_once)
    from app.models.execution import Position, Trade
    from app.models.signal import Match, Signal
    from app.models.token import Token, TokenSnapshot

    now = now_ms()
    with session_scope() as s:
        # posicoes abertas dos testes de risk impedem novas -> fecha todas
        s.query(Position).filter_by(state="open").update({"state": "closed"})
        tid = s.query(Token.id).filter_by(mint=MINT_B).scalar()
        s.add(TokenSnapshot(token_id=tid, ts=now, source="dexscreener",
                            price_usd=0.02, liquidity_usd=80_000))
        m = Match(mint=MINT_B, ts=now, state="match_confirmed",
                  coin_score=80, trader_score_avg=90, n_eff=1.0,
                  signal_score=85)
        s.add(m); s.commit()
        s.add(Signal(match_id=m.id, ts=now, action="enter",
                     state="approved_paper"))
        s.commit()
        n = execute_approved_signals(s)
        assert n >= 1  # inclui sinal residual do teste de match

    with session_scope() as s:
        pos = s.query(Position).filter_by(mint=MINT_B, state="open").first()
        assert pos is not None
        assert pos.qty_open > 0
        assert pos.tp_price_usd > pos.avg_entry_price_usd
        tid = s.query(Token.id).filter_by(mint=MINT_B).scalar()
        # sobe o preco acima do TP
        s.add(TokenSnapshot(token_id=tid, ts=now_ms(), source="dexscreener",
                            price_usd=pos.tp_price_usd * 1.05,
                            liquidity_usd=80_000))
        s.commit()

    stats = paper_monitor_once()
    assert stats["closed"] >= 1
    with session_scope() as s:
        pos = s.query(Position).filter_by(mint=MINT_B,
                                          state="closed").order_by(
            Position.id.desc()).first()
        assert pos.close_reason == "tp"
        assert pos.realized_pnl_usd > 0
        sell = s.query(Trade).filter_by(position_id=pos.id,
                                        side="sell").first()
        assert sell is not None


def test_paper_sl_close(db):
    from app.core.time import now_ms
    from app.database import session_scope
    from app.execution.paper import (execute_approved_signals,
                                     paper_monitor_once)
    from app.models.execution import Position
    from app.models.signal import Match, Signal
    from app.models.token import Token, TokenSnapshot

    now = now_ms()
    with session_scope() as s:
        s.query(Position).filter_by(state="open").update({"state": "closed"})
        tid = s.query(Token.id).filter_by(mint=MINT_B).scalar()
        s.add(TokenSnapshot(token_id=tid, ts=now, source="dexscreener",
                            price_usd=0.02, liquidity_usd=80_000))
        m = Match(mint=MINT_B, ts=now, state="match_confirmed",
                  signal_score=85)
        s.add(m); s.commit()
        s.add(Signal(match_id=m.id, ts=now, action="enter",
                     state="approved_paper"))
        s.commit()
        execute_approved_signals(s)

    with session_scope() as s:
        pos = s.query(Position).filter_by(mint=MINT_B, state="open").first()
        tid = s.query(Token.id).filter_by(mint=MINT_B).scalar()
        s.add(TokenSnapshot(token_id=tid, ts=now_ms(), source="dexscreener",
                            price_usd=pos.sl_price_usd * 0.9,
                            liquidity_usd=80_000))
        s.commit()
    stats = paper_monitor_once()
    with session_scope() as s:
        pos = s.query(Position).filter_by(mint=MINT_B,
                                          state="closed").order_by(
            Position.id.desc()).first()
        assert pos.close_reason == "sl"
        assert pos.realized_pnl_usd < 0
