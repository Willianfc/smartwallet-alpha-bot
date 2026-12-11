"""Paper trading (plano.md B.9).

Entrada: sinais 'approved_paper' -> compra simulada ao preco do ultimo
snapshot (nunca inventado), com slippage estimado parametrizado.

Saida (monitor, a cada ciclo):
- price >= tp_price -> close 'tp'
- price <= sl_price -> close 'sl'
- age > time_stop -> close 'time'
- trailing (opcional, default off)

Custos: ESTIMADOS (slippage_est_bps + fee_est_sol) e marcados como
'estimated' em reasons - paper trading NAO prova custo real; isso so
vem de quotes Jupiter round-trip (FASE 6) ou execucoes reais.

Cada fechamento gera: Trade sell, Position closed, Label do candidato
(resultado triple-barrier para o Quant Lab), PortfolioSnapshot.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.time import now_ms
from ..database import session_scope, write_session
from ..models.execution import (
    Order, PortfolioSnapshot, Position, Trade,
)
from ..models.signal import CandidateEvent, Label, Match, Signal
from ..models.token import Token, TokenCandle, TokenSnapshot
from ..services import settings_service as svc

logger = logging.getLogger(__name__)

FEE_EST_SOL = 0.00012  # base 5000 lamports + priority ~estimativa marcada


def _latest_price(session: Session, mint: str) -> tuple[float | None, int | None]:
    tok = session.scalar(select(Token.id).where(Token.mint == mint))
    if not tok:
        return None, None
    snap = session.scalar(
        select(TokenSnapshot).where(TokenSnapshot.token_id == tok)
        .order_by(TokenSnapshot.ts.desc()).limit(1))
    if not snap or not snap.price_usd:
        return None, None
    return float(snap.price_usd), int(snap.ts)


def _atr_pct(session: Session, mint: str, n: int = 14) -> float | None:
    """ATR% (proxy) dos ultimos n minutos, a partir de snapshots - mesma
    fonte de preco do labeler, para paper e labels terem as mesmas barreiras."""
    from ..coin_engine.features import atr_pct, price_series
    tok = session.scalar(select(Token.id).where(Token.mint == mint))
    if not tok:
        return None
    now = now_ms()
    return atr_pct(price_series(session, tok, now - 20 * 60_000, now), now, n)


def open_paper_position(session: Session, signal: Signal) -> Position | None:
    """Converte um sinal approved_paper em posicao paper aberta."""
    match = session.get(Match, signal.match_id)
    if not match:
        return None
    mint = match.mint
    price, snap_ts = _latest_price(session, mint)
    if price is None:
        signal.state = "rejected_no_price"
        return None

    amount = svc.get_value(session, "position_size_usd", 2.0)
    slip_bps = svc.get_value(session, "slippage_est_bps", 150)
    entry = price * (1 + slip_bps / 10_000)   # piora o preco de entrada

    tp_usd = svc.get_value(session, "take_profit_usd", 0.05)
    tp_pct = tp_usd / amount
    atr = _atr_pct(session, mint)
    sl_cap = svc.get_value(session, "stop_loss_max_usd", 0.30) / amount
    sl_pct = min((atr or 9e9) * svc.get_value(session, "stop_loss_atr_mult", 2.0),
                 sl_cap)
    if sl_pct <= 0 or sl_pct > sl_cap:
        sl_pct = sl_cap

    now = now_ms()
    order = Order(
        idempotency_key=f"paper-{uuid.uuid4().hex[:16]}",
        created_ms=now, mode="paper", side="buy", mint=mint,
        amount_in_usd=amount, state="confirmed", signal_id=signal.id,
        slippage_bps=slip_bps,
        quote={"simulated": True, "price_usd": price, "slip_bps": slip_bps},
    )
    session.add(order)
    session.flush()

    pos = Position(
        mode="paper", mint=mint, opened_ms=now,
        qty_open=amount / entry, cost_usd=amount,
        avg_entry_price_usd=entry,
        tp_price_usd=entry * (1 + tp_pct),
        sl_price_usd=entry * (1 - sl_pct),
        state="open",
    )
    session.add(pos)
    session.flush()

    session.add(Trade(
        position_id=pos.id, order_id=order.id, ts=now, mode="paper",
        side="buy", mint=mint, qty=pos.qty_open, price_usd=entry,
        usd_amount=amount, fees_lamports=int(FEE_EST_SOL * 1e9),
        reasons={"costs": "estimated", "atr_pct": atr,
                 "sl_pct": sl_pct, "tp_pct": tp_pct},
    ))
    signal.state = "executed_paper"
    logger.info("paper BUY %s @ %.8f (tp %.8f sl %.8f)",
                mint[:8], entry, pos.tp_price_usd, pos.sl_price_usd)
    return pos


def _close_position(session: Session, pos: Position, price: float,
                    reason: str) -> None:
    now = now_ms()
    slip_bps = svc.get_value(session, "slippage_est_bps", 150)
    exit_px = price * (1 - slip_bps / 10_000)
    proceeds = pos.qty_open * exit_px
    pnl = proceeds - (pos.cost_usd or 0)
    pos.state = "closed"
    pos.closed_ms = now
    pos.close_reason = reason
    pos.realized_pnl_usd = round(pnl, 6)

    session.add(Trade(
        position_id=pos.id, ts=now, mode="paper", side="sell",
        mint=pos.mint, qty=pos.qty_open, price_usd=exit_px,
        usd_amount=proceeds, fees_lamports=int(FEE_EST_SOL * 1e9),
        reasons={"costs": "estimated", "exit_reason": reason},
    ))
    _write_label(session, pos, reason, entry=pos.avg_entry_price_usd,
                 exit_px=exit_px)
    _portfolio_snapshot(session, mode="paper")
    logger.info("paper SELL %s reason=%s pnl=%.4f",
                pos.mint[:8], reason, pnl)


def _write_label(session: Session, pos: Position, reason: str,
                 entry: float | None, exit_px: float) -> None:
    """Label triple-barrier do candidato que originou a posicao."""
    order = session.scalar(
        select(Trade.order_id).where(Trade.position_id == pos.id)
        .where(Trade.side == "buy"))
    if order:
        sig = session.scalar(
            select(Signal).join(Order, Order.signal_id == Signal.id)
            .where(Order.id == order))
        if sig and sig.match_id:
            m = session.get(Match, sig.match_id)
            if m and m.candidate_id and entry and not session.scalar(
                    select(Label.id).where(Label.candidate_id == m.candidate_id)):
                ret = exit_px / entry - 1.0
                outcome = {"tp": "tp", "sl": "sl"}.get(reason, "timeout")
                session.add(Label(
                    candidate_id=m.candidate_id, outcome=outcome,
                    hit_ts=pos.closed_ms, return_net=ret,
                    holding_s=int((pos.closed_ms - pos.opened_ms) / 1000),
                    computed_ms=now_ms()))


def _portfolio_snapshot(session: Session, mode: str = "paper") -> None:
    capital = svc.get_value(session, "capital_authorized_usd", 20.0)
    realized = session.scalar(
        select(func.coalesce(func.sum(Position.realized_pnl_usd), 0.0))
        .where(Position.mode == mode).where(Position.state == "closed")) or 0.0
    invested = session.scalar(
        select(func.coalesce(func.sum(Position.cost_usd), 0.0))
        .where(Position.mode == mode).where(Position.state == "open")) or 0.0
    equity = capital + realized
    session.add(PortfolioSnapshot(
        ts=now_ms(), mode=mode, total_usd=equity,
        available_usd=equity - invested, invested_usd=invested,
        realized_cum_usd=realized))


def execute_approved_signals(session: Session) -> int:
    sigs = session.scalars(
        select(Signal).where(Signal.state == "approved_paper")
        .where(Signal.action == "enter")).all()
    n = 0
    for sig in sigs:
        if open_paper_position(session, sig):
            n += 1
    return n


def paper_monitor_once() -> dict:
    """Verifica todas as posicoes abertas contra o ultimo preco."""
    stats = {"open": 0, "closed": 0}
    with write_session() as session:
        positions = session.scalars(
            select(Position).where(Position.state == "open")
            .where(Position.mode == "paper")).all()
        stats["open"] = len(positions)
        stats["closed"] = 0
        time_stop = svc.get_value(session, "time_stop_minutes", 60) * 60_000
        now = now_ms()
        for pos in positions:
            price, _ = _latest_price(session, pos.mint)
            if price is None:
                continue
            if pos.tp_price_usd and price >= pos.tp_price_usd:
                _close_position(session, pos, price, "tp")
            elif pos.sl_price_usd and price <= pos.sl_price_usd:
                _close_position(session, pos, price, "sl")
            elif now - pos.opened_ms > time_stop:
                _close_position(session, pos, price, "time")
            else:
                continue
            stats["closed"] += 1
        execute_approved_signals(session)
    return stats


async def run_paper_monitor(app, interval_s: int | None = None) -> None:
    while True:
        with session_scope() as session:
            enabled = svc.get_value(session, "paper_trading_enabled", True)
            interval = interval_s or svc.get_value(
                session, "position_monitor_interval_s", 5)
        try:
            if not enabled or app.state.scanner_paused:
                await asyncio.sleep(5)
                continue
            stats = await asyncio.to_thread(paper_monitor_once)
            if stats["closed"]:
                logger.info("paper_monitor: %s", stats)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("paper_monitor erro")
        await asyncio.sleep(max(interval, 2))
