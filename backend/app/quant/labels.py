"""Labels triple-barrier (tb_v3) para TODOS os CandidateEvents (plano.md B.10).

Sem label em candidato rejeitado nao ha amostra nao enviesada: rotular so
o que foi executado cria selection bias e qualquer modelo treinado nisso
mentiria. Aqui todo candidato com dados de mercado suficientes recebe um
Label:

- FONTE UNICA DE PRECO: snapshots do DexScreener tanto para a entrada
  quanto para o caminho forward. A versao tb_v1 usava candles de swaps
  (precos corrompidos por dust/multi-hop, ate 1e4x de erro) e gerou SLs
  de -95% artificiais - descartada.
- entry: primeiro snapshot com ts >= candidato.ts dentro de uma janela de
  graca (5min). Sem preco de entrada real -> sem label.
- barreiras: tp_pct fixo, sl_pct = min(ATR*mult, cap) com ATR calculado
  SOMENTE em snapshots anteriores a entrada (sem look-ahead), horizonte =
  time_stop_minutes.
- gap de SL: a saida e' o preco observado (pode ser pior que o nivel);
  sl_gap registra a perda alem do nominal. TP sai no nivel (conservador).
- cobertura: se nenhuma barreira foi tocada e o ultimo snapshot esta a
  mais de COVERAGE_MAX_GAP_MS do fim do horizonte, o caminho esta
  incompleto -> sem label (nao se chuta timeout com preco velho).

return_net ja desconta slippage estimado de entrada e saida (marcado
'estimated' - custo real so vem de quotes/execucoes reais).
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..coin_engine.features import atr_pct, price_series
from ..core.time import now_ms
from ..database import session_scope, write_session
from ..models.signal import (
    LABEL_VERSION, CandidateEvent, Label, SignalReason,
)
from ..models.token import Token, TokenSnapshot
from ..services import settings_service as svc

logger = logging.getLogger(__name__)

ENTRY_GRACE_MS = 5 * 60_000
COVERAGE_MAX_GAP_MS = 10 * 60_000
PERMANENT_NO_DATA = ("token_unknown", "no_entry_price", "no_forward_data",
                     "incomplete_forward_data")


def _entry_price(session: Session, tok_id: int, ts: int) -> tuple[float | None, int | None]:
    snap = session.scalar(
        select(TokenSnapshot).where(TokenSnapshot.token_id == tok_id)
        .where(TokenSnapshot.ts >= ts)
        .order_by(TokenSnapshot.ts.asc()).limit(1))
    if snap and snap.price_usd and snap.ts <= ts + ENTRY_GRACE_MS:
        return float(snap.price_usd), int(snap.ts)
    snap = session.scalar(
        select(TokenSnapshot).where(TokenSnapshot.token_id == tok_id)
        .where(TokenSnapshot.ts <= ts)
        .order_by(TokenSnapshot.ts.desc()).limit(1))
    if snap and snap.price_usd and snap.ts >= ts - ENTRY_GRACE_MS:
        return float(snap.price_usd), int(snap.ts)
    return None, None


def _barriers(session: Session, tok_id: int, entry_ts: int,
              entry_price: float) -> tuple[float, float, float, float]:
    amount = svc.get_value(session, "position_size_usd", 2.0)
    tp_pct = svc.get_value(session, "take_profit_usd", 0.05) / amount
    sl_cap = svc.get_value(session, "stop_loss_max_usd", 0.30) / amount
    hist = price_series(session, tok_id, entry_ts - 20 * 60_000, entry_ts)
    atr = atr_pct(hist, entry_ts)
    sl_pct = min((atr or 9e9) * svc.get_value(session, "stop_loss_atr_mult", 2.0),
                 sl_cap)
    if sl_pct <= 0 or sl_pct > sl_cap:
        sl_pct = sl_cap
    return (entry_price * (1 + tp_pct), entry_price * (1 - sl_pct),
            tp_pct, sl_pct)


def _no_data(session: Session, cand_id: int, code: str) -> None:
    """Registra por que o candidato nao pôde ser rotulado (auditavel)."""
    if not session.scalar(select(SignalReason.id).where(
            SignalReason.subject_type == "candidate")
            .where(SignalReason.subject_id == cand_id)
            .where(SignalReason.code == code)):
        session.add(SignalReason(subject_type="candidate",
                                 subject_id=cand_id, code=code,
                                 detail="label indisponivel"))
        session.flush()


def label_candidate(session: Session, cand: CandidateEvent) -> Label | None:
    tok_id = session.scalar(select(Token.id).where(Token.mint == cand.mint))
    if not tok_id:
        _no_data(session, cand.id, "token_unknown")
        return None
    entry, entry_ts = _entry_price(session, tok_id, cand.ts)
    if entry is None or entry_ts is None:
        _no_data(session, cand.id, "no_entry_price")
        return None

    slip = svc.get_value(session, "slippage_est_bps", 150) / 10_000
    horizon = svc.get_value(session, "time_stop_minutes", 60) * 60_000
    eff_entry = entry * (1 + slip)
    tp_lvl, sl_lvl, _, _ = _barriers(session, tok_id, entry_ts, eff_entry)
    end_ts = entry_ts + horizon

    path = [(t, p) for t, p in price_series(session, tok_id, entry_ts, end_ts)
            if t > entry_ts]
    if not path:
        _no_data(session, cand.id, "no_forward_data")
        return None

    outcome, exit_px, hit_ts = None, None, None
    for ts, p in path:
        if p <= sl_lvl:
            outcome, exit_px, hit_ts = "sl", p, ts
            break
        if p >= tp_lvl:
            outcome, exit_px, hit_ts = "tp", tp_lvl, ts
            break
    if outcome is None:
        if end_ts - path[-1][0] > COVERAGE_MAX_GAP_MS:
            _no_data(session, cand.id, "incomplete_forward_data")
            return None
        outcome, exit_px, hit_ts = "timeout", path[-1][1], end_ts

    ret_net = (exit_px * (1 - slip)) / eff_entry - 1.0
    sl_gap = max(0.0, (sl_lvl - exit_px) / eff_entry) if outcome == "sl" else 0.0
    return Label(
        candidate_id=cand.id, outcome=outcome, hit_ts=hit_ts,
        return_net=round(ret_net, 6),
        holding_s=max(0, int(((hit_ts or end_ts) - cand.ts) / 1000)),
        sl_gap=round(sl_gap, 6), computed_ms=now_ms(), version=LABEL_VERSION)


def label_pending_candidates(limit: int = 500) -> dict:
    """Rotula candidatos maduros sem Label tb_v2 (rotula de novo os tb_v1).

    Cada candidato rotula em write_session propria: nao segura write tx
    do lote inteiro e nao toma busy-snapshot de outros escritores.
    """
    stats = {"labeled": 0, "no_data": 0, "relabeled": 0}
    with session_scope() as s:
        horizon = svc.get_value(s, "time_stop_minutes", 60) * 60_000
    cutoff = now_ms() - horizon - ENTRY_GRACE_MS
    with session_scope() as s:
        permanent = select(SignalReason.subject_id).where(
            SignalReason.subject_type == "candidate").where(
            SignalReason.code.in_(PERMANENT_NO_DATA))
        ids = s.scalars(
            select(CandidateEvent.id)
            .outerjoin(Label, Label.candidate_id == CandidateEvent.id)
            .where(CandidateEvent.ts <= cutoff)
            .where((Label.id.is_(None)) | (Label.version != LABEL_VERSION))
            .where(CandidateEvent.id.notin_(permanent))
            .order_by(CandidateEvent.ts.asc()).limit(limit)).all()
    for cid in ids:
        with write_session() as ws:
            c = ws.get(CandidateEvent, cid)
            lab = label_candidate(ws, c)
            if not lab:
                stats["no_data"] += 1
                continue
            old = ws.scalar(select(Label).where(Label.candidate_id == cid))
            if old:
                for f in ("outcome", "hit_ts", "return_net", "holding_s",
                          "sl_gap", "computed_ms", "version"):
                    setattr(old, f, getattr(lab, f))
                stats["relabeled"] += 1
            else:
                ws.add(lab)
                stats["labeled"] += 1
    return stats
