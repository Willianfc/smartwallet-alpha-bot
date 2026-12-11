"""Settings nao-secretas persistidas em SQLite + seed de defaults.

Segredos (API keys, keypair) NUNCA entram nesta tabela - vivem em .env/arquivos.
O painel apenas informa se cada segredo esta configurado.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..core.time import now_ms
from ..models.system import AuditLog, Setting

# key -> (default, value_type, group)
DEFAULTS: dict[str, tuple[Any, str, str]] = {
    # Capital
    "capital_authorized_usd": (20.0, "float", "capital"),
    "position_size_usd": (2.0, "float", "capital"),
    "max_open_positions": (2, "int", "capital"),
    "min_sol_reserve": (0.05, "float", "capital"),
    "reinvest_profits": (False, "bool", "capital"),
    # TP/SL
    "take_profit_usd": (0.05, "float", "exits"),
    "stop_loss_atr_mult": (2.0, "float", "exits"),
    "stop_loss_max_usd": (0.30, "float", "exits"),
    "trailing_stop_enabled": (False, "bool", "exits"),
    "time_stop_minutes": (60, "int", "exits"),
    # Scores / thresholds
    "coin_score_min": (70.0, "float", "match"),
    "trader_score_min": (80.0, "float", "match"),
    "n_eff_min": (2.0, "float", "match"),
    "min_liquidity_usd": (5000.0, "float", "match"),
    "ev_margin_usd": (0.01, "float", "match"),
    "slippage_bps_max": (300, "int", "match"),
    # Risco / kill switch
    "max_daily_loss_usd": (2.0, "float", "risk"),
    "max_weekly_loss_usd": (5.0, "float", "risk"),
    "max_consecutive_losses": (3, "int", "risk"),
    "max_drawdown_pct": (25.0, "float", "risk"),
    "max_trades_per_day": (10, "int", "risk"),
    # Scanner
    "discovery_interval_s": (60, "int", "scanner"),
    "discovery_enabled": (True, "bool", "scanner"),
    "market_update_interval_s": (60, "int", "scanner"),
    "market_update_max_tokens": (90, "int", "scanner"),
    "position_monitor_interval_s": (5, "int", "scanner"),
    # Ingestao on-chain
    "ingestion_enabled": (True, "bool", "scanner"),
    "ingestion_max_pairs": (15, "int", "scanner"),  # getTransaction domina quota RPC
    "ingestion_poll_s": (90, "int", "scanner"),  # intervalo base; pares frios dobram ate 300s
    # Wallet Engine (FASE 3)
    "wallet_engine_enabled": (True, "bool", "wallet"),
    "wallet_engine_interval_s": (300, "int", "wallet"),
    "wallet_monitor_enabled": (True, "bool", "wallet"),
    "wallet_monitor_interval_s": (60, "int", "wallet"),
    "wallet_discovery_lookback_d": (7, "int", "wallet"),
    # Execucao
    "execution_mode": ("paper", "str", "execution"),  # paper | real (real exige arming)
    # Match Engine + paper trading (FASE 4)
    "trading_enabled": (True, "bool", "execution"),   # kill switch geral
    "paper_trading_enabled": (True, "bool", "execution"),
    "match_engine_enabled": (True, "bool", "match"),
    "match_engine_interval_s": (15, "int", "match"),
    "match_cooldown_ms": (30 * 60_000, "int", "match"),
    "market_data_stale_ms": (120_000, "int", "match"),
    "slippage_est_bps": (150, "int", "execution"),   # estimativa p/ paper
}

SECRET_KEYS = [
    "pumpfun_api_key", "bitquery_token", "helius_api_key",
    "alchemy_api_key", "tatum_api_key", "jupiter_api_key", "solana_keypair_path", "api_token",
]


def seed_defaults(session: Session, actor: str = "system") -> int:
    inserted = 0
    existing = set(session.scalars(select(Setting.key)).all())
    for key, (default, vtype, group) in DEFAULTS.items():
        if key in existing:
            continue
        session.add(Setting(
            key=key, value=json.dumps(default), value_type=vtype,
            group=group, updated_ms=now_ms(), updated_by=actor,
        ))
        inserted += 1
    return inserted


def get_all(session: Session) -> dict[str, dict]:
    rows = session.scalars(select(Setting)).all()
    return {
        r.key: {
            "value": json.loads(r.value),
            "value_type": r.value_type,
            "group": r.group,
            "updated_ms": r.updated_ms,
        }
        for r in rows
    }


def get_value(session: Session, key: str, default: Any = None) -> Any:
    row = session.get(Setting, key)
    return json.loads(row.value) if row else default


def set_value(session: Session, key: str, value: Any, actor: str) -> Setting:
    row = session.get(Setting, key)
    old = json.loads(row.value) if row else None
    if row is None:
        if key not in DEFAULTS:
            raise KeyError(f"Setting desconhecida: {key}")
        _, vtype, group = DEFAULTS[key]
        row = Setting(key=key, value="", value_type=vtype, group=group,
                      updated_ms=now_ms(), updated_by=actor)
        session.add(row)
    row.value = json.dumps(value)
    row.updated_ms = now_ms()
    row.updated_by = actor
    session.add(AuditLog(
        ts=now_ms(), actor=actor, action="setting.update",
        subject=key, old_value=json.dumps(old), new_value=json.dumps(value),
    ))
    return row


def secret_status(settings) -> dict[str, bool]:
    """Informa quais segredos estao configurados - sem expor valores."""
    return {
        "pumpfun_api_key": bool(settings.pumpfun_api_key),
        "bitquery_token": bool(settings.bitquery_token),
        "helius_api_key": bool(settings.helius_api_key),
        "alchemy_api_key": bool(settings.alchemy_api_key),
        "tatum_api_key": bool(settings.tatum_api_key),
        "jupiter_api_key": bool(settings.jupiter_api_key),
        "solana_keypair_path": bool(settings.solana_keypair_path),
        "api_token": bool(settings.api_token),
        "solana_rpc_custom": settings.solana_rpc_http != "https://api.mainnet-beta.solana.com",
    }
