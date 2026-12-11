"""Reconstrucao de ciclos de posicao a partir de swaps (plano.md B.3).

Metodo: custo medio ponderado por ciclo.
- buy: qty += |delta_token|; cost += |delta_sol| ; spent += |delta_sol|
- sell: avg = cost/qty; realized += |sd| - sold*avg; cost -= sold*avg; qty -= sold
- ciclo fecha quando qty volta a ~0 (dust threshold)
- se o primeiro trade do mint for SELL -> custo desconhecido
  (tokens vieram por transferencia/airdrop - plano G17: NAO inventar basis)

PnL realizado em SOL. USD e derivativo (preco SOL na epoca, se conhecido).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select

from ..database import session_scope, write_session
from ..models.wallet import Wallet, WalletPosition, WalletTrade

logger = logging.getLogger(__name__)

DUST_PCT = 0.001  # 0.1% da posicao maxima = considerado fechado


@dataclass
class CycleResult:
    mint: str
    opened_ms: int
    closed_ms: int | None
    qty_bought: float
    qty_sold: float
    spent_sol: float        # SOL total gasto em compras do ciclo
    proceeds_sol: float     # SOL total recebido em vendas do ciclo
    realized_pnl_sol: float | None  # None se basis desconhecido
    cost_basis_known: bool
    holding_ms: int | None
    closed: bool


def reconstruct_cycles(trades: list[dict], mint: str = "") -> list[CycleResult]:
    """Reconstroi ciclos de UMA wallet num MINT. Funcao pura - testavel.

    trades: [{'ts', 'side', 'token_amount', 'sol_amount'}]
    (token_amount assinado: buy>0, sell<0)
    """
    cycles: list[CycleResult] = []
    cur: dict | None = None
    max_qty = 0.0

    for t in sorted(trades, key=lambda x: x["ts"]):
        td = t.get("token_amount") or 0.0
        sd = abs(t.get("sol_amount") or 0.0)
        side = t["side"]

        if cur is None:
            cur = {"opened": t["ts"], "qty": 0.0, "bought": 0.0, "sold": 0.0,
                   "cost": 0.0, "spent": 0.0, "proceeds": 0.0, "realized": 0.0,
                   "known": side == "buy"}
            max_qty = 0.0

        if side == "buy" and td > 0:
            cur["qty"] += td
            cur["bought"] += td
            cur["cost"] += sd
            cur["spent"] += sd
        elif side == "sell" and td < 0:
            sold = abs(td)
            avg_cost = cur["cost"] / cur["qty"] if cur["qty"] > 0 else None
            cur["qty"] -= sold
            cur["sold"] += sold
            cur["proceeds"] += sd
            if avg_cost is not None:
                cur["realized"] += sd - sold * avg_cost
                cur["cost"] -= sold * avg_cost
            else:
                # vendeu sem basis visivel: custo desconhecido
                cur["known"] = False
        max_qty = max(max_qty, cur["qty"])

        if max_qty > 0 and cur["qty"] <= max_qty * DUST_PCT and cur["sold"] > 0:
            cycles.append(CycleResult(
                mint=mint, opened_ms=cur["opened"], closed_ms=t["ts"],
                qty_bought=cur["bought"], qty_sold=cur["sold"],
                spent_sol=cur["spent"], proceeds_sol=cur["proceeds"],
                realized_pnl_sol=cur["realized"] if cur["known"] else None,
                cost_basis_known=cur["known"],
                holding_ms=t["ts"] - cur["opened"], closed=True,
            ))
            cur = None
            max_qty = 0.0

    if cur is not None and (cur["bought"] > 0 or cur["sold"] > 0):
        cycles.append(CycleResult(
            mint=mint, opened_ms=cur["opened"], closed_ms=None,
            qty_bought=cur["bought"], qty_sold=cur["sold"],
            spent_sol=cur["spent"], proceeds_sol=cur["proceeds"],
            realized_pnl_sol=cur["realized"] if cur["known"] else None,
            cost_basis_known=cur["known"], holding_ms=None, closed=False,
        ))
    return cycles


def rebuild_positions(wallet_id: int) -> dict:
    """Reconstroi todos os ciclos de uma wallet -> wallet_positions."""
    stats = {"cycles": 0, "open": 0, "closed": 0, "unknown_basis": 0}
    with write_session() as session:
        wallet = session.get(Wallet, wallet_id)
        if not wallet:
            return stats
        trades = session.scalars(
            select(WalletTrade).where(WalletTrade.wallet_id == wallet_id)
            .order_by(WalletTrade.ts)
        ).all()

        by_mint: dict[str, list[dict]] = {}
        for t in trades:
            by_mint.setdefault(t.mint, []).append({
                "ts": t.ts, "side": t.side,
                "token_amount": t.token_amount, "sol_amount": t.sol_amount,
            })

        session.query(WalletPosition).filter(
            WalletPosition.wallet_id == wallet_id).delete()

        for mint, ts_list in by_mint.items():
            for c in reconstruct_cycles(ts_list, mint=mint):
                session.add(WalletPosition(
                    wallet_id=wallet_id, mint=mint,
                    opened_ms=c.opened_ms, closed_ms=c.closed_ms,
                    qty_open=max(c.qty_bought - c.qty_sold, 0.0),
                    cost_basis_sol=c.spent_sol or None,
                    cost_basis_known=c.cost_basis_known,
                    status="open" if not c.closed else "closed",
                    realized_pnl_sol=c.realized_pnl_sol,
                ))
                stats["cycles"] += 1
                stats["open" if not c.closed else "closed"] += 1
                if not c.cost_basis_known:
                    stats["unknown_basis"] += 1
    return stats
