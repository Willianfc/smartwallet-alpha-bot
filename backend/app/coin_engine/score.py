"""Coin Score (0-100): qualidade estrutural do token para entrada.

Componentes (pesos sao HIPOTESES - calibracao vem do Quant Lab, FASE 5):
- liquidez          30%  (log scale, $5k -> 0, $500k -> 1)
- momentum 30m      20%  (sigmoide em retorno 30m; sem candles -> neutro)
- atividade/volume  15%  (vol_h1 / liq, cap 2)
- pressao compradora 15% (buy_sell_ratio m5 squashed; sem dado -> neutro)
- idade              10% (>72h maduro; <1h muito novo penaliza)

Penalidades duras:
- liquidez < min_liquidity_usd -> score = 0 (gate separado tambem barra)
- snapshot velho (>5min) -> x0.3 (dados stale nao geram confianca)
- idade < 15min -> x0.5 (janela de snipers/dump)

Sem snapshot nenhum -> None (incalculavel).
"""

from __future__ import annotations

import math


def _sig(x: float, center: float = 0.0, scale: float = 1.0) -> float:
    return 1 / (1 + math.exp(-(x - center) / scale))


def coin_score(f: dict, min_liquidity_usd: float = 5000.0) -> float | None:
    if f.get("price_usd") is None and f.get("liquidity_usd") is None:
        return None

    liq = f.get("liquidity_usd") or 0.0
    if liq <= 0:
        return 0.0

    # Liquidez: log-normalizada entre $5k e $500k
    liq_s = max(0.0, min(1.0,
        (math.log10(max(liq, 1)) - math.log10(5000))
        / (math.log10(500_000) - math.log10(5000))))

    # Momentum 30m: sigmoide centrada em +10%
    r30 = f.get("ret_30m")
    mom_s = _sig(r30, center=0.10, scale=0.15) if r30 is not None else 0.5

    # Atividade: vol_h1 / liquidez (rotacao), cap em 2 -> normalizado /2
    vh1, liq_v = f.get("volume_h1"), f.get("liquidity_usd")
    act_s = min((vh1 / liq_v) / 2.0, 1.0) if vh1 and liq_v else 0.0

    # Pressao compradora m5: ratio >1 bom; squashed em log(ratio)
    bsr = f.get("buy_sell_ratio_m5")
    press_s = _sig(math.log(bsr), center=0.0, scale=0.5) \
        if bsr and bsr > 0 else 0.5

    # Idade: <1h=0.2, >72h=1.0 (linear em log)
    age = f.get("age_hours")
    if age is None:
        age_s = 0.5
    elif age < 1:
        age_s = 0.2
    elif age > 72:
        age_s = 1.0
    else:
        age_s = 0.2 + 0.8 * (math.log(age) / math.log(72))

    score = 100 * (0.30 * liq_s + 0.20 * mom_s + 0.15 * act_s
                   + 0.15 * press_s + 0.10 * age_s)

    if liq < min_liquidity_usd:
        score = 0.0
    if (f.get("snapshot_age_ms") or 0) > 5 * 60_000:
        score *= 0.3
    if age is not None and age < 0.25:
        score *= 0.5

    return round(max(0.0, min(score, 100.0)), 2)
