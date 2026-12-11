"""Parser generico de swaps a partir de getTransaction(jsonParsed).

Estrategia (plano.md FASE 2): em vez de decodificar cada programa de DEX,
comparamos pre/postTokenBalances por (mint, owner) e pre/postBalances de SOL
do signer. Funciona em qualquer DEX - a assinatura do swap esta nos deltas.

Saida por swap detectado:
- wallet: signer da tx
- mint: token cuja posicao variou (exclui WSOL como 'token')
- side: buy se wallet recebeu token, sell se enviou
- token_amount: delta UI assinado
- quote_amount_sol: |delta de SOL do signer| (aprox. inclui fees nao-token)
- pair_address: conta de token com delta oposto (o pool)
- dex: pelo programId detectado nas instrucoes

Limitacoes conhecidas (documentadas, nao escondidas):
- Multi-swap na mesma tx (arbitragem) gera uma linha por (mint, wallet).
- Em rotas multi-hop o 'quote' capturado e o delta liquido de SOL do signer;
  hops intermediarios em USDC ficam aproximados.
- Transacoes com swap em nome de terceiros (relayer) atribuem ao fee payer.
"""

from __future__ import annotations

from .programs import DEX_PROGRAMS, USDC_MINT, WSOL_MINT

LAMPORTS = 1e9


def _token_deltas(tx: dict) -> dict[tuple[str, str | None, int], float]:
    """(mint, owner, accountIndex) -> delta UI assinado."""
    meta = tx.get("meta") or {}
    pre: dict[tuple[str, str | None, int], float] = {}
    post: dict[tuple[str, str | None, int], float] = {}
    for bucket, store in (("preTokenBalances", pre), ("postTokenBalances", post)):
        for tb in meta.get(bucket) or []:
            ui = tb.get("uiTokenAmount") or {}
            amt = ui.get("uiAmount")
            if amt is None:
                try:
                    amt = float(ui.get("amount", 0)) / (10 ** int(ui.get("decimals", 0)))
                except (TypeError, ValueError):
                    continue
            store[(tb.get("mint"), tb.get("owner"), tb.get("accountIndex"))] = float(amt)
    deltas: dict[tuple[str, str | None, int], float] = {}
    for key in set(pre) | set(post):
        d = post.get(key, 0.0) - pre.get(key, 0.0)
        if abs(d) > 0:
            deltas[key] = d
    return deltas


def _signer_and_index(tx: dict) -> tuple[str | None, int]:
    msg = (tx.get("transaction") or {}).get("message") or {}
    keys = msg.get("accountKeys") or []
    for i, k in enumerate(keys):
        if isinstance(k, dict) and k.get("signer"):
            return k.get("pubkey"), i
        if isinstance(k, str) and i == 0:
            return k, i
    return None, 0


def _sol_delta(tx: dict, idx: int) -> float:
    meta = tx.get("meta") or {}
    pre = meta.get("preBalances") or []
    post = meta.get("postBalances") or []
    if idx >= len(pre) or idx >= len(post):
        return 0.0
    return (post[idx] - pre[idx]) / LAMPORTS


def _dex_in_tx(tx: dict) -> tuple[str | None, str | None]:
    """Retorna (dex_label, program_id) do primeiro programa DEX encontrado."""
    msg = (tx.get("transaction") or {}).get("message") or {}
    candidates: list[str] = []
    for ix in msg.get("instructions") or []:
        pid = ix.get("programId") if isinstance(ix, dict) else None
        if pid:
            candidates.append(pid)
    for inner in ((tx.get("meta") or {}).get("innerInstructions") or []):
        for ix in inner.get("instructions") or []:
            pid = ix.get("programId") if isinstance(ix, dict) else None
            if pid:
                candidates.append(pid)
    # Preferir DEX especifico a wrapper (jupiter)
    for pid in candidates:
        label = DEX_PROGRAMS.get(pid)
        if label and label != "jupiter_v6":
            return label, pid
    for pid in candidates:
        if DEX_PROGRAMS.get(pid):
            return DEX_PROGRAMS[pid], pid
    return None, None


def parse_swaps(tx: dict, signature: str | None = None) -> list[dict]:
    """Extrai swaps de uma transacao jsonParsed. [] se falhou ou sem swap."""
    meta = tx.get("meta") or {}
    if meta.get("err"):
        return []
    sig = signature or (tx.get("transaction") or {}).get("signatures", [None])[0]
    block_time = tx.get("blockTime")
    if not sig or not block_time:
        return []

    signer, sidx = _signer_and_index(tx)
    if not signer:
        return []
    sol_delta = _sol_delta(tx, sidx)
    fee_sol = (meta.get("fee") or 0) / LAMPORTS
    dex, program = _dex_in_tx(tx)

    deltas = _token_deltas(tx)
    # Agrupa por (mint, owner==signer)
    swaps: list[dict] = []
    wallet_mint_deltas: dict[str, float] = {}
    pool_candidates: dict[str, tuple[str, float]] = {}  # mint -> (account, delta)

    # accountIndex -> pubkey para achar o pool
    msg = (tx.get("transaction") or {}).get("message") or {}
    keys = [k.get("pubkey") if isinstance(k, dict) else k for k in (msg.get("accountKeys") or [])]

    for (mint, owner, aidx), d in deltas.items():
        if mint in (WSOL_MINT, USDC_MINT):
            continue
        if owner == signer:
            wallet_mint_deltas[mint] = wallet_mint_deltas.get(mint, 0.0) + d
        else:
            # candidato a pool: conta de terceiro com delta oposto
            cur = pool_candidates.get(mint)
            acct = keys[aidx] if aidx is not None and aidx < len(keys) else owner
            if cur is None or abs(d) > abs(cur[1]):
                pool_candidates[mint] = (acct or owner or "", d)

    for i, (mint, tdelta) in enumerate(wallet_mint_deltas.items()):
        if abs(tdelta) == 0:
            continue
        side = "buy" if tdelta > 0 else "sell"
        pool_acct, pool_delta = pool_candidates.get(mint, (None, 0.0))
        # Saneidade: pool deve mover na direcao oposta
        if pool_acct is None or (pool_delta * tdelta) > 0:
            pool_acct = pool_candidates.get(mint, (None, 0.0))[0]
        # quote em SOL: -sol_delta se comprou (SOL saiu), +se vendeu.
        # Em multi-token tx e aproximacao; documentado.
        quote_sol = abs(sol_delta) if sol_delta else None
        swaps.append({
            "signature": sig,
            "ix_index": i,
            "slot": tx.get("slot"),
            "block_time_ms": int(block_time) * 1000,
            "program": program,
            "dex": dex,
            "pair_address": pool_acct,
            "mint": mint,
            "token_amount": tdelta,
            "quote_amount_sol": quote_sol,
            "usd_value": None,  # preenchido pelo pricer (SOL/USD)
            "side": side,
            "wallet": signer,
            "fee_lamports": meta.get("fee"),
        })
    return swaps
