"""Match Engine (plano.md B.8, G6/G11).

Gatilho: buys recentes em smart_wallet_events (wallets nao-bot).
Toda avaliacao gera CandidateEvent + Match + SignalReasons -
aprovados E rejeitados (sem rejeicao nao ha amostra nao enviesada).

Gates (ordem; cada veto vira SignalReason):
1. token conhecido/ativo e nao-blacklistado
2. dados de mercado frescos (snapshot < stale_ms)
3. seguranca: checagens on-chain (veto reprovado -> rejeita)
4. liquidez >= min_liquidity_usd
5. coin_score >= coin_score_min
6. trader_score medio >= trader_score_min (wallets confirmantes)
7. n_eff >= n_eff_min (confirmacoes INDEPENDENTES - clusters contam ~1)
8. cooldown: mesmo mint nao re-entra dentro de match_cooldown_ms
9. EV: p_tp ainda nao estimado (modelo = FASE 5) -> registrado como
   'ev_not_estimated'; em paper segue, em REAL sera bloqueante.

Aprovado -> Match 'match_confirmed' + Signal(action=enter) ->
execucao paper (ou real, quando armado - hoje sempre paper).
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict

from sqlalchemy import func, select

from ..coin_engine.features import compute_features
from ..coin_engine.score import coin_score
from ..coin_engine.security import (
    checks_fresh, fetch_checks, persist_checks, vetoed,
)
from ..core.time import now_ms
from ..database import session_scope, write_session
from ..integrations.solana_rpc import SolanaRpc
from ..models.signal import CandidateEvent, Match, MatchWallet, Signal, SignalReason
from ..models.token import Token, TokenBlacklist
from ..models.wallet import (
    SmartWalletEvent, Wallet, WalletRanking, WalletTimingEvent,
)
from ..risk.risk import check_entry
from ..services import settings_service as svc
from ..wallet_engine.graph import wallet_independence_map

logger = logging.getLogger(__name__)

EVENT_WINDOW_MS = 15 * 60_000     # buys na mesma janela confirmam juntas


def _latest_scores(session, wallet_ids: list[int]) -> dict[int, float]:
    if not wallet_ids:
        return {}
    sub = (select(WalletRanking.wallet_id, func.max(WalletRanking.ts).label("ts"))
           .where(WalletRanking.wallet_id.in_(wallet_ids))
           .where(WalletRanking.scope == "overall")
           .group_by(WalletRanking.wallet_id).subquery())
    rows = session.execute(
        select(WalletRanking.wallet_id, WalletRanking.score)
        .join(sub, (WalletRanking.wallet_id == sub.c.wallet_id)
              & (WalletRanking.ts == sub.c.ts))
    ).all()
    return {w: s for w, s in rows if s is not None}


def _reason(session, subject_type: str, subject_id: int, code: str,
            detail: str = "") -> None:
    session.add(SignalReason(subject_type=subject_type, subject_id=subject_id,
                             code=code, detail=detail[:250]))


def n_eff_of(wallet_ids: list[int], indep: dict[int, dict]) -> float:
    """Confirmacoes independentes: cluster conta como 1, isolada como 1."""
    groups: dict[int, int] = defaultdict(int)
    solo = 0
    for wid in wallet_ids:
        cid = (indep.get(wid) or {}).get("cluster_id")
        if cid:
            groups[cid] += 1
        else:
            solo += 1
    return float(solo + len(groups))


async def register_unknown_mints(dex, mints: list[str],
                                 max_fetch: int = 8) -> int:
    """Registra tokens desconhecidos que smart wallets compraram.

    Buys de smart wallets em mints fora do scanner sao sinal de cobertura:
    registra token + par primario + snapshot via DexScreener para o match
    avaliar dados reais e o labeler conseguir rotular depois. Limitado por
    ciclo para respeitar rate limit (1 chamada por mint).
    """
    from ..scanner.discovery import _snapshot, _upsert_pair, _upsert_token
    from ..integrations.dexscreener import normalize_pair, pick_primary_pair
    registered = 0
    with session_scope() as session:
        existing = set(session.scalars(
            select(Token.mint).where(Token.mint.in_(mints))).all())
    for mint in [m for m in mints if m not in existing][:max_fetch]:
        try:
            pairs = await dex.token_pairs(mint)
        except Exception as e:
            logger.debug("token_pairs %s: %s", mint[:8], e)
            pairs = []
        primary = pick_primary_pair(pairs, mint) if pairs else None
        np = normalize_pair(primary) if primary else None
        with write_session() as session:
            tid = _upsert_token(
                session, mint, symbol=(np or {}).get("symbol"),
                name=(np or {}).get("name"), origin="smart_wallet_buy",
                chain_created_ms=(np or {}).get("pair_created_ms"))
            if tid and np and np.get("pair_address"):
                _upsert_pair(session, tid, np)
                _snapshot(session, tid, np, "dexscreener")
                registered += 1
    return registered


def evaluate_mint(session, mint: str, events: list,
                  indep: dict) -> Match:
    """Avalia um mint com seus eventos de buy. Retorna o Match persistido."""
    now = now_ms()
    cand = CandidateEvent(
        mint=mint, ts=now, feature_version="coin_v1",
        detection_lag_ms=max((e.detection_lag_ms or 0) for e in events),
    )
    session.add(cand)
    session.flush()

    match = Match(candidate_id=cand.id, mint=mint, ts=now,
                  state="watchlist", reasons={})
    session.add(match)
    session.flush()
    rejects: list[str] = []
    R = lambda code, d="": (_reason(session, "match", match.id, code, d),
                            rejects.append(code))

    # --- gate 1/2: token + dados frescos
    tok = session.scalar(select(Token).where(Token.mint == mint))
    if not tok:
        R("token_unknown")
    elif tok.status != "active":
        R("token_not_active", tok.status)
    if session.scalar(select(TokenBlacklist).where(TokenBlacklist.mint == mint)):
        R("token_blacklisted")

    feats = compute_features(session, mint) if tok else None
    cand.context = feats
    cand.feature_version = (feats or {}).get("feature_version")
    if not feats or feats.get("price_usd") is None:
        R("no_market_data")

    # --- gate 3: seguranca on-chain (checks garantidos na fase async
    # anterior - aqui dentro NAO pode haver await: write_session em cima
    # de await deadlocka o event loop)
    vetos = vetoed(session, tok.id) if tok else []
    for v in vetos:
        R("security_veto", v)

    # --- gate 4/5: liquidez + coin score
    min_liq = svc.get_value(session, "min_liquidity_usd", 5000.0)
    if feats and (feats.get("liquidity_usd") or 0) < min_liq:
        liq = feats.get("liquidity_usd")
        R("low_liquidity", f"{liq if liq is not None else 'n/d'}<{min_liq:.0f}")
    cs = coin_score(feats, min_liq) if feats else None
    match.coin_score = cs
    cs_min = svc.get_value(session, "coin_score_min", 70.0)
    if cs is None:
        R("coin_score_unavailable")
    elif cs < cs_min:
        R("coin_score_low", f"{cs:.1f}<{cs_min:.0f}")

    # --- gate 6/7: wallets confirmantes + independencia
    wids = sorted({e.wallet_id for e in events})
    scores = _latest_scores(session, wids)
    ts_min = svc.get_value(session, "trader_score_min", 80.0)
    scored = [s for s in scores.values() if s >= ts_min]
    match.n_wallets = len(wids)
    # media de TODAS as wallets pontuadas (nao so as qualificadas): o score
    # continuo vira feature do Quant Lab, que mede se score maior prevê
    # retorno maior em vez de assumir o corte fixo.
    all_scores = list(scores.values())
    match.trader_score_avg = (sum(all_scores) / len(all_scores)) \
        if all_scores else None
    if not scored:
        R("no_qualified_wallet", f"{len(wids)} buys, 0 com score>={ts_min:.0f}")
    neff = n_eff_of(wids, indep)
    match.n_eff = neff
    neff_min = svc.get_value(session, "n_eff_min", 2.0)
    if neff < neff_min:
        R("n_eff_low", f"{neff:.1f}<{neff_min:.0f}")
    for e in events:
        session.add(MatchWallet(
            match_id=match.id, wallet_id=e.wallet_id,
            trader_score=scores.get(e.wallet_id),
            weight=(scores.get(e.wallet_id) or 0) / 100.0,
            event_ts=e.ts))

    # --- timing: media dos lambdas das compras (se computado)
    lams = session.scalars(
        select(WalletTimingEvent.timing_lambda)
        .where(WalletTimingEvent.mint == mint)
        .where(WalletTimingEvent.timing_lambda.isnot(None))
        .order_by(WalletTimingEvent.buy_ts.desc()).limit(10)).all()
    match.timing_score = sum(lams) / len(lams) if lams else None

    # --- gate 8: cooldown por mint
    from ..models.execution import Position
    if session.scalar(select(Position.id).where(Position.mint == mint)
                      .where(Position.state == "open")):
        R("position_already_open")
    recent = session.scalar(
        select(Match.id).where(Match.mint == mint)
        .where(Match.state == "match_confirmed")
        .where(Match.ts >= now - svc.get_value(
            session, "match_cooldown_ms", 30 * 60_000)))
    if recent:
        R("match_cooldown")

    # --- gate 9: EV com p_tp do modelo aprovado (FASE 5)
    tp = svc.get_value(session, "take_profit_usd", 0.05)
    sl = svc.get_value(session, "stop_loss_max_usd", 0.30)
    match.required_win_rate = sl / (tp + sl) if tp + sl > 0 else None
    from ..quant import service as qsvc
    pred = qsvc.predict(session, match, cand)
    if pred is None:
        match.p_tp = None
        match.ev_net_usd = None
        _reason(session, "match", match.id, "ev_not_estimated",
                "sem modelo aprovado; paper segue, real bloqueia")
    else:
        match.model_version_id = pred["model_version_id"]
        match.p_tp = pred["p_tp"]
        match.p_tp_lcb = pred["p_tp_lcb"]
        match.ev_net_usd = pred["ev_net_usd"]
        match.ev_lcb_usd = pred["ev_lcb_usd"]
        margin = svc.get_value(session, "ev_margin_usd", 0.0)
        if pred["ev_lcb_usd"] is not None and pred["ev_lcb_usd"] <= margin:
            R("ev_negative",
              f"ev_lcb={pred['ev_lcb_usd']:.4f}<=margin {margin:.4f}")
        _reason(session, "match", match.id, "ev_estimated",
                f"model={pred['model_version_id']} p_tp={pred['p_tp']}")

    # --- risk gates (ultimo; vetos de portfolio)
    vetoes = check_entry(session, mint, feats.get("snapshot_age_ms")
                         if feats else None, mode="paper")
    for v in vetoes:
        R("risk_veto", v)

    match.signal_score = _signal_score(cs, match.trader_score_avg,
                                       neff, match.timing_score)
    match.reasons = {"rejections": rejects,
                     "features_summary": {k: (feats or {}).get(k)
                     for k in ("liquidity_usd", "mcap_usd", "ret_30m",
                               "buy_sell_ratio_m5", "age_hours")}}

    if rejects:
        match.state = "entry_rejected"
        return match

    match.state = "match_confirmed"
    sig = Signal(match_id=match.id, ts=now_ms(), action="enter",
                 state="approved_paper",
                 reasons={"signal_score": match.signal_score})
    session.add(sig)
    session.flush()
    _reason(session, "signal", sig.id, "approved",
            f"signal_score={match.signal_score}")
    return match


def _signal_score(cs, ts_avg, neff, timing) -> float | None:
    """Combinacao heuristica (HIPOTESE - calibrar na FASE 5)."""
    if cs is None:
        return None
    parts = [0.40 * cs / 100.0]
    parts.append(0.35 * (ts_avg or 0) / 100.0)
    parts.append(0.15 * min(neff or 0, 5) / 5.0)
    parts.append(0.10 * (timing if timing is not None else 0.5))
    return round(100 * sum(parts), 2)


async def evaluate_pending_events(rpc=None) -> dict:
    """Processa buys nao processados -> matches."""
    stats = {"events": 0, "mints": 0, "confirmed": 0, "rejected": 0}
    now = now_ms()
    with session_scope() as session:
        events = session.scalars(
            select(SmartWalletEvent)
            .where(SmartWalletEvent.processed == False)  # noqa: E712
            .where(SmartWalletEvent.event_type == "buy")
            .where(SmartWalletEvent.ts >= now - EVENT_WINDOW_MS)
        ).all()
        if not events:
            return stats
        # descarta wallets bot/bloqueadas antes de agrupar
        wmap = {w.id: w for w in session.scalars(
            select(Wallet).where(Wallet.id.in_({e.wallet_id for e in events}))
        ).all()}
        events = [e for e in events
                  if wmap.get(e.wallet_id) and not wmap[e.wallet_id].is_bot
                  and wmap[e.wallet_id].status != "blocked"]
        stats["events"] = len(events)
        by_mint: dict[str, list] = defaultdict(list)
        for e in events:
            by_mint[e.mint].append(e)
        indep = await asyncio.to_thread(wallet_independence_map)
        stats["mints"] = len(by_mint)
        event_ids = [e.id for e in events]
        # registra mints desconhecidos (sinal de cobertura) antes de avaliar
        try:
            from ..integrations.dexscreener import DexScreenerClient
            dex = DexScreenerClient()
            try:
                n_new = await register_unknown_mints(
                    dex, sorted(by_mint, key=lambda m: -len(by_mint[m])))
                if n_new:
                    stats["new_tokens"] = n_new
                    logger.info("match_engine: %d tokens novos via buys",
                                n_new)
            finally:
                await dex.close()
        except Exception:
            logger.debug("register_unknown_mints falhou", exc_info=True)
    # Fase async de seguranca: fetch RPC FORA de qualquer write_session
    # (o lock de escrita e' threading.RLock - atravessar await com ele
    # deadlocka o event loop). Persiste em tx curta por mint.
    if rpc and by_mint:
        with session_scope() as s:
            tok_map = dict(s.execute(
                select(Token.mint, Token.id)
                .where(Token.mint.in_(list(by_mint)))).all())
            stale = {m: tid for m, tid in tok_map.items()
                     if not checks_fresh(s, tid)}
        for mint, tid in stale.items():
            try:
                results = await fetch_checks(rpc, mint)
            except Exception as e:
                logger.debug("security fetch %s: %s", mint[:8], e)
                results = []
            if results:
                with write_session() as ws:
                    persist_checks(ws, tid, results)
    # Cada mint avalia em transacao propria e curta (sem await dentro),
    # em thread separada para nao bloquear o event loop no lote inteiro.
    def _eval_one(mint: str, ev_ids: list[int]) -> str:
        with write_session() as m_session:
            ev_objs = m_session.query(SmartWalletEvent).filter(
                SmartWalletEvent.id.in_(ev_ids)).all()
            m = evaluate_mint(m_session, mint, ev_objs, indep)
            return m.state

    for mint, evs in by_mint.items():
        try:
            state = await asyncio.to_thread(
                _eval_one, mint, [e.id for e in evs])
            stats["confirmed" if state == "match_confirmed"
                  else "rejected"] += 1
        except Exception:
            logger.exception("evaluate %s", mint[:8])
            stats["rejected"] += 1
    with write_session() as session:
        session.query(SmartWalletEvent).filter(
            SmartWalletEvent.id.in_(event_ids)).update(
            {"processed": True}, synchronize_session=False)
    return stats


async def run_match_engine(app, interval_s: int | None = None) -> None:
    rpc = SolanaRpc()
    while True:
        with session_scope() as session:
            enabled = svc.get_value(session, "match_engine_enabled", True)
            interval = interval_s or svc.get_value(
                session, "match_engine_interval_s", 15)
        try:
            if not enabled or app.state.scanner_paused:
                await asyncio.sleep(5)
                continue
            stats = await evaluate_pending_events(rpc)
            if stats["events"]:
                logger.info("match_engine: %s", stats)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("match_engine erro")
        await asyncio.sleep(max(interval, 5))
