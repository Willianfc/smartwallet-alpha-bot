"""Grafo de wallets: co-buy, sincronizacao, clusters, N_efetivo (plano B.6).

Arestas entre wallets quando:
- compraram o mesmo mint dentro de COBUY_WINDOW_MS (co-buy)
- trades sincronizados em >= SYNC_MIN_MINTS mints (sincronia)
- funding comum seria ideal; depende de Helius/Bitquery (documentado)

Componentes conectados formam clusters. Para o Match Engine, um cluster
conta como N_eff ~ 1 + (k-1)*rho onde rho < 1 desconta dependencia.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from itertools import combinations

from sqlalchemy import select

from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from ..core.time import now_ms
from ..database import session_scope, write_session
from ..models.wallet import SmartWalletEvent, WalletCluster, WalletRelationship

logger = logging.getLogger(__name__)

COBUY_WINDOW_MS = 120_000     # 2 min
MIN_COBUYS_EDGE = 2           # minimo de co-buys para aresta
SYNC_MIN_MINTS = 3
RHO_DEP = 0.3                 # desconto de dependencia intra-cluster


def build_co_buy_edges(lookback_ms: int = 30 * 86_400_000) -> dict:
    """Constroi grafo wallet->wallet a partir de smart_wallet_events."""
    since = now_ms() - lookback_ms
    stats = {"events": 0, "pairs": 0, "edges": 0}
    with write_session() as session:
        events = session.execute(
            select(SmartWalletEvent.wallet_id, SmartWalletEvent.mint,
                   SmartWalletEvent.ts)
            .where(SmartWalletEvent.event_type == "buy")
            .where(SmartWalletEvent.ts >= since)
        ).all()
        stats["events"] = len(events)

        by_mint: dict[str, list[tuple[int, int]]] = defaultdict(list)
        for wid, mint, ts in events:
            by_mint[mint].append((wid, ts))

        pair_mints: dict[tuple[int, int], set] = defaultdict(set)
        pair_ts_gaps: dict[tuple[int, int], list[int]] = defaultdict(list)
        for mint, lst in by_mint.items():
            lst.sort(key=lambda x: x[1])
            for (w1, t1), (w2, t2) in combinations(lst, 2):
                if w1 == w2:
                    continue
                gap = t2 - t1
                if gap > COBUY_WINDOW_MS:
                    break
                key = (min(w1, w2), max(w1, w2))
                pair_mints[key].add(mint)
                pair_ts_gaps[key].append(gap)
        stats["pairs"] = len(pair_mints)

        edges = {k: v for k, v in pair_mints.items()
                 if len(v) >= MIN_COBUYS_EDGE}
        stats["edges"] = len(edges)

        _persist_relationships(session, edges, pair_ts_gaps)
        _persist_clusters(session, edges, pair_ts_gaps)
    return stats


def _persist_relationships(session, edges: dict, gaps: dict) -> None:
    """Arestas co_buy -> wallet_relationships (idempotente)."""
    now = now_ms()
    for (a, b), mints in edges.items():
        g = gaps.get((a, b), [])
        median_gap = sorted(g)[len(g) // 2] if g else None
        stmt = sqlite_insert(WalletRelationship).values(
            wallet_a_id=a, wallet_b_id=b, rel_type="co_buy",
            score=float(len(mints)),
            independence=max(0.0, 1.0 - len(mints) / 10.0),
            evidence={"mints": sorted(mints), "median_gap_ms": median_gap},
            first_seen_ms=now, last_seen_ms=now,
        ).on_conflict_do_update(
            index_elements=["wallet_a_id", "wallet_b_id", "rel_type"],
            set_={"score": float(len(mints)), "last_seen_ms": now,
                  "evidence": {"mints": sorted(mints),
                               "median_gap_ms": median_gap}},
        )
        session.execute(stmt)


def _persist_clusters(session, edges: dict, gaps: dict) -> None:
    """Union-find -> WalletCluster por componente."""
    parent: dict[int, int] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for (a, b) in edges:
        union(a, b)

    comps: dict[int, list[int]] = defaultdict(list)
    for w in {x for e in edges for x in e}:
        comps[find(w)].append(w)

    for members in comps.values():
        if len(members) < 2:
            continue
        synced = sum(len(v) for k, v in gaps.items()
                     if k[0] in members and k[1] in members)
        session.add(WalletCluster(
            created_ms=now_ms(), method="co_buy_sync",
            members=sorted(members),
            evidence={"size": len(members), "edge_count": synced,
                      "n_eff": n_eff(len(members))},
        ))


def n_eff(k: int, rho: float = RHO_DEP) -> float:
    """Tamanho efetivo de um cluster de k wallets dependentes.

    N_eff = k / (1 + (k-1)*rho): rho=0 -> k (independentes);
    rho=1 -> 1 (totalmente correlacionadas).
    """
    return k / (1 + (k - 1) * rho)


def wallet_independence_map() -> dict[int, dict]:
    """Mapa wallet_id -> {cluster_id, n_eff} para uso no Match Engine."""
    out: dict[int, dict] = {}
    with session_scope() as session:
        clusters = session.scalars(
            select(WalletCluster).order_by(WalletCluster.id.desc())
        ).all()
        seen = set()
        for c in clusters:  # mais recente vence por wallet
            for wid in c.members or []:
                if wid not in seen:
                    seen.add(wid)
                    out[wid] = {"cluster_id": c.id,
                                "n_eff": (c.evidence or {}).get("n_eff", 1)}
    return out
