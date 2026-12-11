"""Testes FASE 5: labels triple-barrier, dataset, walk-forward, gates."""

import numpy as np
import pytest

MINT_Q = "MintQ7777777777777777777777777777777777777"


@pytest.fixture()
def db():
    from app.database import apply_migrations
    apply_migrations()
    yield


def _seed_token_with_path(path_fn, n_fwd=80, pre=20):
    """Token + snapshots: `pre` antes do candidato (ATR), `n_fwd` depois.

    path_fn(i) -> multiplicador do preco base (0.01) no minuto i forward.
    """
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.token import Token, TokenSnapshot
    now = now_ms()
    t0 = now - 4 * 3600_000
    cand_ts = t0 + (pre + 5) * 60_000
    with session_scope() as s:
        t = s.query(Token).filter_by(mint=MINT_Q).one_or_none()
        if not t:
            t = Token(mint=MINT_Q, symbol="Q", first_seen_ms=t0,
                      status="active")
            s.add(t); s.commit()
            t = s.query(Token).filter_by(mint=MINT_Q).one()
        if s.query(TokenSnapshot).filter_by(token_id=t.id).first():
            return t.id, cand_ts
        # historia pre-candidato: oscila +-1% (ATR ~2%)
        for i in range(pre):
            s.add(TokenSnapshot(token_id=t.id, ts=t0 + i * 60_000,
                                source="dexscreener",
                                price_usd=0.01 * (1.01 if i % 2 else 0.99)))
        # snapshot de entrada logo apos o candidato
        s.add(TokenSnapshot(token_id=t.id, ts=cand_ts + 30_000,
                            source="dexscreener", price_usd=0.01,
                            liquidity_usd=200_000))
        for i in range(1, n_fwd + 1):
            s.add(TokenSnapshot(token_id=t.id, ts=cand_ts + i * 60_000,
                                source="dexscreener",
                                price_usd=0.01 * path_fn(i)))
        s.commit()
        return t.id, cand_ts


def _cand(ts, mint=MINT_Q):
    from app.database import session_scope
    from app.models.signal import CandidateEvent
    with session_scope() as s:
        c = CandidateEvent(mint=mint, ts=ts, context={})
        s.add(c); s.commit()
        return c.id


# ---------- Labels triple-barrier ----------

def test_label_tp_hit(db):
    from app.database import session_scope
    from app.models.signal import CandidateEvent, Label
    from app.quant.labels import label_candidate, label_pending_candidates
    _, cand_ts = _seed_token_with_path(lambda i: 1.05)
    cid = _cand(cand_ts)
    with session_scope() as s:
        lab = label_candidate(s, s.get(CandidateEvent, cid))
        assert lab is not None
        assert lab.outcome == "tp"
        assert lab.return_net > 0


def test_label_sl_hit(db):
    from app.database import session_scope
    from app.models.signal import CandidateEvent
    from app.quant.labels import label_candidate
    MINT_S = "MintS8888888888888888888888888888888888888"
    global MINT_Q
    old = MINT_Q; MINT_Q = MINT_S
    try:
        _, cand_ts = _seed_token_with_path(lambda i: 0.85)
        cid = _cand(cand_ts, mint=MINT_S)
        with session_scope() as s:
            lab = label_candidate(s, s.get(CandidateEvent, cid))
            assert lab is not None and lab.outcome == "sl"
            assert lab.return_net < 0
    finally:
        MINT_Q = old


def test_label_sl_gap_exits_at_observed_price(db):
    """Preco despenca alem do SL: saida e' o preco observado (gap), nao o
    nivel nominal - a perda real e' registrada em sl_gap."""
    from app.database import session_scope
    from app.models.signal import CandidateEvent
    from app.quant.labels import label_candidate
    MINT_P = "MintP9999999999999999999999999999999999999"
    global MINT_Q
    old = MINT_Q; MINT_Q = MINT_P
    try:
        _, cand_ts = _seed_token_with_path(lambda i: 0.5)
        cid = _cand(cand_ts, mint=MINT_P)
        with session_scope() as s:
            lab = label_candidate(s, s.get(CandidateEvent, cid))
            assert lab is not None and lab.outcome == "sl"
            assert lab.return_net < -0.4 and lab.sl_gap > 0.2
            from app.models.signal import LABEL_VERSION
            assert lab.version == LABEL_VERSION
    finally:
        MINT_Q = old


def test_label_incomplete_coverage_not_labeled(db):
    """Sem barreira tocada e sem snapshots ate o fim do horizonte: nao se
    chuta timeout com preco velho."""
    from app.database import session_scope
    from app.models.signal import CandidateEvent
    from app.quant.labels import label_candidate
    MINT_I = "MintI1111111111111111111111111111111111111"
    global MINT_Q
    old = MINT_Q; MINT_Q = MINT_I
    try:
        _, cand_ts = _seed_token_with_path(lambda i: 1.0, n_fwd=10)
        cid = _cand(cand_ts, mint=MINT_I)
        with session_scope() as s:
            assert label_candidate(s, s.get(CandidateEvent, cid)) is None
    finally:
        MINT_Q = old


def test_label_timeout_flat(db):
    from app.database import session_scope
    from app.models.signal import CandidateEvent
    from app.quant.labels import label_candidate
    MINT_T = "MintT0000000000000000000000000000000000000"
    global MINT_Q
    old = MINT_Q; MINT_Q = MINT_T
    try:
        _, cand_ts = _seed_token_with_path(lambda i: 1.0)
        cid = _cand(cand_ts, mint=MINT_T)
        with session_scope() as s:
            lab = label_candidate(s, s.get(CandidateEvent, cid))
            assert lab is not None and lab.outcome == "timeout"
    finally:
        MINT_Q = old


def test_label_no_entry_price(db):
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.signal import CandidateEvent, SignalReason
    from app.quant.labels import label_candidate
    with session_scope() as s:
        c = CandidateEvent(mint="MintNoPrice11111111111111111111111111",
                           ts=now_ms() - 3 * 3600_000, context={})
        s.add(c); s.commit()
        lab = label_candidate(s, c)
        assert lab is None
        r = s.query(SignalReason).filter_by(
            subject_type="candidate", subject_id=c.id).first()
        assert r is not None


def test_label_skips_immature(db):
    """Candidato recente (dentro do horizonte) nao e rotulado ainda."""
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.signal import CandidateEvent, Label
    from app.quant.labels import label_pending_candidates
    with session_scope() as s:
        c = CandidateEvent(mint=MINT_Q, ts=now_ms() - 60_000, context={})
        s.add(c); s.commit()
        label_pending_candidates()
        # candidatos maduros de outros testes podem rotular; este nao pode
        assert s.query(Label).filter_by(candidate_id=c.id).first() is None


# ---------- Dataset ----------

def test_dataset_build(db):
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.signal import CandidateEvent, Label, Match
    from app.quant.dataset import build_dataset, FEATURES
    now = now_ms() - 3 * 3600_000
    with session_scope() as s:
        c = CandidateEvent(mint="MintDS1111111111111111111111111111",
                           ts=now, feature_version="coin_v2",
                           context={"liquidity_usd": 1e5,
                                            "mcap_usd": 1e6,
                                            "ret_30m": 0.1})
        s.add(c); s.commit()
        s.add(Match(candidate_id=c.id, mint=c.mint, ts=now,
                    state="entry_rejected", coin_score=50, n_eff=2.0,
                    signal_score=40))
        s.add(Label(candidate_id=c.id, outcome="tp",
                    return_net=0.02, computed_ms=now))
        s.commit()
        ds = build_dataset(s)
        assert ds["n"] >= 1
        # dataset ordenado por ts: localiza a amostra pelo candidate_id
        idx = ds["candidate_ids"].index(c.id)
        row = ds["X"][idx]
        assert len(row) == len(FEATURES)
        assert row[0] == 50            # coin_score
        assert ds["y"][idx] == 1       # tp -> 1


# ---------- Walk-forward ----------

def test_walk_forward_insufficient():
    from app.quant.model import walk_forward
    X = np.random.default_rng(0).normal(size=(10, 5))
    y = np.array([0, 1] * 5)
    out = walk_forward(X, y)
    assert out["status"] == "insufficient_data"


def test_walk_forward_separable():
    """Dados separaveis devem dar AUC OOS > 0.5 (sanidade do pipeline)."""
    from app.quant.model import walk_forward
    rng = np.random.default_rng(1)
    n = 200
    X = rng.normal(size=(n, 6))
    y = (X[:, 0] + rng.normal(scale=0.3, size=n) > 0).astype(int)
    out = walk_forward(X, y, n_folds=4)
    assert out["status"] == "ok"
    assert out["auc_oos"] is not None and out["auc_oos"] > 0.7
    assert out["brier_oos"] < 0.25


# ---------- Train cycle + gates ----------

def test_train_cycle_no_model_without_data(db):
    """Sem amostra suficiente: registra BacktestRun honesto, nao treina."""
    from app.database import session_scope
    from app.models.ml import BacktestRun, ModelVersion
    from app.quant.service import train_cycle
    with session_scope() as s:
        n_models_before = s.query(ModelVersion).count()
        out = train_cycle(s)
        assert out["status"] in ("no_data", "single_class") or \
            out["walk_forward"]["status"] == "insufficient_data"
        assert s.query(ModelVersion).count() == n_models_before
        if out["status"] != "no_data":
            assert s.query(BacktestRun).count() >= 1


def test_promotion_gates_reject_bad_model(db):
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.ml import ModelVersion
    from app.quant.service import promote
    with session_scope() as s:
        mv = ModelVersion(name="p_tp_test", created_ms=now_ms(),
                          algorithm="logistic", status="candidate",
                          metrics={"status": "ok", "oos_n": 10,
                                   "auc_oos": 0.51,
                                   "brier_oos": 0.30,
                                   "baseline_brier_oos": 0.25})
        s.add(mv); s.commit()
        ok, reasons = promote(s, mv.id)
        assert not ok
        assert any("oos_n_low" in r for r in reasons)
        assert any("auc_oos_low" in r for r in reasons)


def test_promotion_gates_approve_good_model(db):
    """Modelo que passa nos gates pode ser aprovado."""
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.ml import ModelVersion
    from app.quant.service import promote
    with session_scope() as s:
        mv = ModelVersion(name="p_tp_test_good", created_ms=now_ms(),
                          algorithm="logistic", status="candidate",
                          metrics={"status": "ok", "oos_n": 60,
                                   "auc_oos": 0.68, "brier_oos": 0.18,
                                   "baseline_brier_oos": 0.24,
                                   "replay": {"monte_carlo": {
                                       "p_total_positive": 0.95}}})
        s.add(mv); s.commit()
        ok, reasons = promote(s, mv.id)
        assert ok, reasons
        assert mv.status == "approved"


def test_ev_gate_uses_approved_model(db):
    """Com modelo aprovado, o match recebe p_tp/ev real em vez de
    'ev_not_estimated'."""
    import pickle
    import tempfile
    from app.core.time import now_ms
    from app.database import session_scope
    from app.models.ml import ModelVersion
    from app.quant import model as qm
    from app.quant.dataset import FEATURES

    # treina um pipeline simples em dados sinteticos separaveis
    rng = np.random.default_rng(3)
    X = rng.normal(size=(120, len(FEATURES)))
    y = (X[:, 0] + rng.normal(scale=0.4, size=120) > 0).astype(int)
    pipe = qm._make_pipeline().fit(X, y)
    art = tempfile.NamedTemporaryFile(suffix=".pkl", delete=False)
    art.write(pickle.dumps(pipe)); art.close()

    with session_scope() as s:
        for m in s.query(ModelVersion).filter_by(status="approved"):
            m.status = "retired"
        mv = ModelVersion(name="p_tp_gate", created_ms=now_ms(),
                          algorithm="logistic", status="approved",
                          artifact_path=art.name,
                          hyperparams={"base_rate": 0.3, "n_train": 120},
                          metrics={"status": "ok"})
        s.add(mv); s.commit()
        from app.quant import service as qsvc
        qsvc._model_cache.clear()

        from app.models.signal import CandidateEvent, Match
        cand = CandidateEvent(mint="MintEV111111111111111111111111111",
                              ts=now_ms(), context={"liquidity_usd": 1e5})
        s.add(cand); s.commit()
        match = Match(candidate_id=cand.id, mint=cand.mint, ts=now_ms(),
                      state="watchlist", coin_score=75, n_eff=2.0,
                      signal_score=70)
        pred = qsvc.predict(s, match, cand)
        assert pred is not None
        assert 0 < pred["p_tp"] < 1
        assert pred["model_version_id"] == mv.id
        assert pred["ev_net_usd"] is not None
        assert pred["p_tp_lcb"] != pred["p_tp"]  # shrinkage aplicado
