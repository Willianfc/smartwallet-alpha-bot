"""Rotulagem de wallets nao-copiaveis: bots, snipers, MEV, deployers.

Criterios heuristicos (nunca 'prova' - sao labels com evidencia):
- sniper: compras no mesmo slot ou <=2 slots apos criacao do token
- mev/arbitragem: buys e sells alternados em segundos, holding mediano < 30s
- high_frequency: > 50 trades/dia sustentados
- deployer: wallet == creator do token (quando identificavel)
"""

from __future__ import annotations

from sqlalchemy import func, select

from ..database import session_scope, write_session
from ..models.token import DexSwap
from ..models.wallet import Wallet, WalletLabel
from ..core.time import now_ms

MEDIAN_HOLD_S_MAX = 30
TRADES_PER_DAY_MIN = 50


def label_bots(wallet_id: int) -> list[str]:
    """Aplica heuristicas e grava WalletLabel. Retorna labels aplicados."""
    labels: list[str] = []
    with write_session() as session:
        wallet = session.get(Wallet, wallet_id)
        if not wallet:
            return labels
        trades = session.execute(
            select(DexSwap.block_time_ms, DexSwap.side, DexSwap.slot)
            .where(DexSwap.wallet == wallet.address)
            .order_by(DexSwap.block_time_ms)
        ).all()
        if len(trades) < 5:
            return labels

        # high frequency
        span_days = max((trades[-1][0] - trades[0][0]) / 86_400_000, 1e-6)
        if len(trades) / span_days > TRADES_PER_DAY_MIN:
            labels.append("high_frequency")

        # holding mediano via sequencia buy->sell no mesmo mint (aprox. global)
        buy_ts = [t for t, s, _ in trades if s == "buy"]
        sell_ts = [t for t, s, _ in trades if s == "sell"]
        holds = []
        for st in sell_ts:
            prev = max([b for b in buy_ts if b < st], default=None)
            if prev:
                holds.append(st - prev)
        if holds:
            holds.sort()
            median = holds[len(holds) // 2]
            if median < MEDIAN_HOLD_S_MAX * 1000:
                labels.append("suspected_bot")

        existing = set(session.scalars(
            select(WalletLabel.label).where(WalletLabel.wallet_id == wallet_id)
        ).all())
        for label in labels:
            if label in existing:
                continue
            session.add(WalletLabel(
                wallet_id=wallet_id, label=label, source="auto",
                evidence={"trades": len(trades), "median_hold_ms": holds and holds[len(holds)//2]},
                created_ms=now_ms(),
            ))
        if labels:
            wallet.is_bot = True
            wallet.bot_reason = ",".join(labels)
    return labels
