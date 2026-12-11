# PROJECT STATUS — SmartWallet Alpha Bot

Atualizado: 2026-11-04 (fim da FASE 5)

## Concluído

### FASE 1 — Fundação (completa)
- [x] Estrutura do projeto (`backend/`, `frontend/`, `scripts/`)
- [x] `config.py` com pydantic-settings, `DATA_DIR`/`SECRETS_DIR` fora do OneDrive (`C:\swab-data`, `C:\swab-secrets`), tudo via `pathlib` e env
- [x] SQLite: WAL, foreign_keys, synchronous=NORMAL, busy_timeout
- [x] Alembic configurado + migration inicial com **45 tabelas** (`caf3ef974848`)
- [x] Logging central (console + arquivo JSON rotativo) com **máscara de segredos** (keypair base58, JSON de 64 bytes, `pf_live_`, headers de auth)
- [x] Auth por `X-API-Token` em todos os endpoints de escrita (middleware + dep); token efêmero gerado no boot se `API_TOKEN` vazia
- [x] Bind `127.0.0.1`, CORS restrito ao Vite
- [x] Endpoints: `/api/health`, `/api/ping`, `/api/overview`, `/api/settings` (GET/PUT com audit_log), `/api/execution/arm|disarm`, `/api/system-logs`, `/api/alerts`, `/api/risk-events`, `/api/audit-log`, `/api/bot/state`, `/api/system/backup`, `/api/tokens`, `/api/wallets/ranking`, `/api/wallets/{addr}`, `/api/matches`, `/api/positions`, `/api/trades`, `/api/orders`, `/api/quant/summary`, WS `/api/ws/events`
- [x] Arming de execução real: exige `ENABLE_REAL_TRADING=true` + keypair + `execution_mode=real` + frase + token; **desarmado a cada boot**
- [x] Backup SQLite via API de backup online (seguro com WAL) + rotação + verificação de integridade
- [x] Seed de 25 settings não-secretas (capital US$20, posição US$2, TP US$0,05, limites de risco, thresholds, intervalos)
- [x] Frontend React+TS+Vite+Tailwind+Router: layout dark + **10 telas** (Overview, Scanner, Wallets, Wallet Detail, Matches, Positions, Trades, Quant Lab, Orders, Settings, Logs)
- [x] Estado vazio explícito em todas as telas — **zero dados falsos**
- [x] Scripts Windows (PowerShell) e Linux (bash): install, start-backend, start-frontend, backup
- [x] `.env` e `.env.example`
- [x] 7 testes pytest passando; `tsc --noEmit` + `vite build` ok
- [x] Boot real verificado: `GET /api/health` → ok, DB em `C:\swab-data\swab.db`

## Funcionando agora
- Backend sobe, aplica migrations, seeda settings, expõe API completa
- Frontend compila e serve; telas Settings e Logs 100% funcionais; demais telas mostram estado vazio honesto
- Status das integrações mostra o que está/ não está configurado
- **Scanner ativo com dados reais**: discovery DexScreener (51+ candidatos/ciclo), snapshots de mercado em lote, ingestão on-chain de swaps reais (pumpfun_curve + pumpswap parseados via pre/post balances), candles 1m construídos dos swaps, SOL/USD via DexScreener

### FASE 2 — Dados e Scanner (completa, verificada com dados reais)
- [x] `integrations/base.py`: token bucket, cache TTL, retry exp+jitter, circuit breaker, `api_events` persistidos
- [x] Adapters: DexScreener (discovery + batch 30 mints), Solana RPC (HTTP + logsSubscribe WS), Jupiter `/order` (quote-only + round_trip), GeckoTerminal (OHLCV fallback), Pump.fun (todas as rotas relevantes — aguarda key), Bitquery (GraphQL + subscription), Helius (parsed tx + holders DAS), RugCheck (report)
- [x] `swap_parser.py`: parser genérico via pre/postTokenBalances + delta SOL do signer (funciona em qualquer DEX); program IDs **verificados** (pump.fun curve `6EF8rr…`, PumpSwap `pAMMBay…`, Raydium, Orca, Meteora, Jupiter v6)
- [x] Ingestor por polling (`getSignaturesForAddress` + `getTransaction`), idempotente por `(signature, ix_index)`
- [x] Candle builder 1m a partir de `dex_swaps` (preço USD via SOL/USD)
- [x] Fila de prioridade (atividade + novidade + posição aberta), discovery loop 60s, market loop 20s, ingestão 10s, supervisor de workers
- [x] `/api/scanner/status` + `/api/scanner/watched-pairs`; tela Scanner mostra preço/liq/mcap/vol reais
- [x] 18 testes passando

### FASE 3 — Wallet Engine (completa, verificada com dados reais)
- [x] `wallet_engine/discovery.py`: early buyers de tokens vencedores nos `dex_swaps` (+100% em 30min, ≥2 wins → candidata `observed`)
- [x] `wallet_engine/bots.py`: rotulagem `high_frequency` / `suspected_bot` por frequência e holding mediano — heurística, nunca prova; bots saem do ranking
- [x] `wallet_engine/backfill.py`: **importação gratuita de `dex_swaps`** + backfill RPC (`getSignatures`+`getTransaction`, mesmo parser da ingestão); `wallet_trades` + `smart_wallet_events` idempotentes
- [x] `wallet_engine/positions.py`: ciclos por custo médio ponderado — buys parciais, dust-close, **basis desconhecido quando o 1º trade é sell** (não inventa custo)
- [x] `wallet_engine/metrics.py`: PnL/ROI, **win rate LCB (Beta-Binomial)**, **expectancy LCB (winsorizada + shrinkage)**, profit factor, MDD da equity, consistência semanal, top-1 share, holding — incalculável → `None`
- [x] `wallet_engine/score.py`: Trader Score 0-100 (expectancy 40%, WR 20%, consistência 15%, PF 15%, DD 10% + bônus timing), penalidade ×0.5 por concentração top-1>50%, escala parcial n<20 ciclos, `persistence_test` Spearman entre janelas (G5)
- [x] `wallet_engine/timing.py`: price_before (fundo local **sem lookahead**), prices_after 5m/30m/2h/24h, MFE/MAE, excess vs SOL, `timing_lambda` (1.0 = entrou no fundo), `entry_delay_ms`, `timing_vs_low_ms` → colunas novas na migração `045e9398f524`
- [x] `wallet_engine/graph.py`: arestas co-buy (mesmo mint <2min, ≥2 mints) → `wallet_relationships` (upsert), componentes → `wallet_clusters`, `n_eff = k/(1+(k-1)·ρ)` com ρ=0.3
- [x] `wallet_engine/engine.py` + `run_wallet_monitor`: ciclo completo supervisionado (discovery→import→backfill→labels→positions→timing→graph→rankings→promoção `observed→watch` por score), monitor adaptativo de wallets `watch`/`qualified` com `detection_lag_ms`
- [x] API `api/wallets.py`: `GET /api/wallets` (lista+métricas+rank), `GET .../ranking?scope`, `GET .../clusters`, `GET .../{address}` (detalhe completo), `POST .../watch|block` (auth), `POST /engine/run` (diagnóstico)
- [x] Frontend: Wallets com abas Ranking/Wallets/Clusters; WalletDetail com métricas LCB, ciclos, timing, trades — tudo real, estado vazio honesto
- [x] 18 testes FASE 3 (total **36/36**): ciclos, basis desconhecido, métricas, penalidades do score, n_eff, discovery, timing, idempotência, API 404/401
- [x] Ciclo real validado: 434 buys analisados, 5 wallets descobertas, 16 trades de uma wallet, 8 ciclos, 3 arestas co-buy, 1 bot rotulado — `scored:0` **correto** (nenhuma tem ≥5 ciclos ainda)

### FASE 4 — Coin + Match + Risk + Paper (completa, validada com dados reais)
- [x] `coin_engine/features.py`: vetor de features as_of=now (snapshot, momentum 5m/30m/1h de candles, volatilidade, buyers h1 on-chain, idade) — só dados <= agora
- [x] `coin_engine/security.py`: checagens on-chain do mint via `getAccountInfo` — mint/freeze authority, Token-2022 (transferFee>0, permanentDelegate, transferHook, nonTransferable) → veto; cache 24h em `token_security_checks`; sem dado = desconhecido, nunca assumido seguro
- [x] `coin_engine/score.py`: Coin Score 0-100 (liquidez log, momentum sigmoide, atividade, pressão B/S, idade; penalidades: liq<min→0, stale×0.3, <15min×0.5) — pesos são hipóteses até a FASE 5
- [x] `risk/risk.py`: gates pré-trade (trading_enabled kill switch, max posições, trades/dia, perda diária/semanal, perdas consecutivas, drawdown vs capital, dados stale) → `risk_events` persistidos
- [x] `match_engine/engine.py`: buys de smart wallets → `candidate_events` + `matches` + `signal_reasons` para aprovados E rejeitados; gates: token, dados frescos, segurança, liquidez, Coin≥70, Trader≥80, N_eff≥2 (cluster=1 confirmação), cooldown 30min, posição aberta; EV registrado como `ev_not_estimated` (p_tp exige modelo — FASE 5; paper segue, real bloqueia)
- [x] `execution/paper.py`: sinais `approved_paper` → posição ao preço real do snapshot + slippage estimado (150bps, marcado "estimated"); TP (+US$0.05/US$2), SL (min(ATR×2, US$0.30)), time-stop 60min; fechamento → Trade, Label triple-barrier do candidato, PortfolioSnapshot
- [x] Workers: `match_engine` (15s), `paper_monitor` (5s), supervisionados
- [x] API `/api/signals`; Matches no frontend agora mostra coluna de rejeições
- [x] 15 testes FASE 4 (total **51/51**)
- [x] **Ciclo real validado**: 4 avaliações de buys reais de smart wallets — todas `entry_rejected` com razões explícitas (coin baixo, wallets sem score ainda, n_eff<2, vetos de risco). Sistema se recusa a operar sem confluência — comportamento pretendido

### FASE 5 — Quant Lab (completa)
- [x] `quant/labels.py`: triple-barrier para TODOS os candidatos (rejeitados inclusos — sem amostra enviesada). Entrada = 1º snapshot >= ts do candidato (graça 5min); TP/SL = mesmas barreiras do paper com ATR sem lookahead; mesma barra TP+SL conta SL (conservador); gap de SL sai no open (sl_gap); fallback snapshots; sem dados = SignalReason auditável, nunca label inventado
- [x] `quant/dataset.py`: 14 features as_of (scores, n_eff, timing, liquidez/mcap log, retornos, B/S, vol, idade) + y = outcome 'tp'
- [x] `quant/model.py`: walk-forward janela expansiva (LR + imputação mediana + scaler), AUC só com 2 classes, Brier/logloss/ECE; `insufficient_data` honesto; p_tp_lcb com shrinkage para a base rate
- [x] `quant/backtest.py`: replay OOS por EV>margem com PnL dos labels; baseline always_enter; Monte Carlo bootstrap (IC90, P(lucro>0)); ablação por permutação (delta Brier)
- [x] `quant/service.py`: `train_cycle()` (rotula→dataset→WF→fit final→ModelVersion 'candidate' + BacktestRun + ModelPredictions); `promote()` com gates (oos_n>=30, auc>0.55, brier<baseline, MC P(lucro)>90%) — nada se aprova sozinho; `predict()` alimenta o Match Engine
- [x] Match Engine: `ev_not_estimated` virou gate real — com modelo aprovado, ev_lcb<=margem → `ev_negative`; sem modelo, segue `ev_not_estimated` (real bloqueia)
- [x] `quant/worker.py`: rotula a cada 60s, retreina a cada 1h (nunca promove automaticamente)
- [x] API `/api/quant/*` (train/labels/models/promote/predictions/backtests/dataset); tela QuantLab com dataset, métricas OOS, backtests, botão promover
- [x] 13 testes FASE 5 (total **64/64**); test.db agora reseta por run (isolamento entre execuções)
- [x] Bug real corrigido: POST /watch em wallet já na watchlist → get-or-create (era 500)


## Correção de qualidade de dados e custos (auditoria pós-FASE 5)
- **Bug de dados (crítico, corrigido):** candles de swaps tinham preços até 1e4x errados (dust/multi-hop) e geravam SLs de -95% artificiais; o modelo anterior (AUC 0,44) foi treinado nisso. Agora **fonte única de preço = snapshots** (entrada, caminho do label, momentum, volatilidade, ATR, descoberta de wallets). Swaps com |SOL| < 0,01 são descartados dos candles/descoberta.
- Labels versionados (`labels.version`): tb_v1 (candles, descartado), tb_v2 (snapshots, TP 2,5% < custo), **tb_v3** (snapshots, TP 10%/SL 10%). Dataset só usa tb_v3 + `coin_v2`. Sem cobertura de preço até o fim do horizonte -> sem label (não se chuta timeout).
- Features: `vol_15m` era sempre NaN (chave errada); agora calculada. `trader_score_avg` passa a ser a média de TODAS as wallets pontuadas (feature contínua), o gate continua exigindo wallet qualificada.
- Wallets: descoberta usa snapshots (não preço de swap); `wallet_snapshots.metrics` agora traz `oos_*` (só ciclos após a descoberta) para medir viés de seleção.
- **Custo medido (Jupiter quote round-trip, US$4):** 132 bps (liq ~343k), 220 (~93k), 240 (~46k), 336 (~5k). O 150 bps/lado assumido é realista para liquidez baixa.
- **`GET /api/quant/sensitivity`**: entrando em TODOS os candidatos, as 16 combinações TP(5-30%) x SL(5-20%) têm retorno líquido médio entre -4,8% e -7,8% (erro-padrão 0,3-0,7%) = negativo e significativo. Nenhuma barreira salva entrada incondicional; a vantagem, se existir, tem de vir da seleção (wallet+token), ainda sem amostra.
- tb_v3 ao vivo: 878 labels, TP 21,5% (+8,4% líquido), SL 58% (-11,3%), timeout 20% (-3,3%); média -5,5%.
- Settings ao vivo: take_profit_usd=0,40, stop_loss_max_usd=0,40 (posição US$4). DEFAULTS do código não mudaram (testes dependem deles).
- Dica de ambiente: pytest interrompido deixa processo vivo travando `.test-data/test.db`; matar o pytest órfão antes de rodar de novo.

## Pendente (próximas fases, ver plano.md §C.3)
- **Go/No-Go**: acumular candidatos rotulados em paper até os gates quantitativos passarem de verdade — sem OOS suficiente nenhum modelo é aprovado e o real permanece bloqueado
- **FASE 6**: carteira dedicada, Jupiter `/order`+`/execute`, state machine real, reconciliação — **somente após Go/No-Go**
- **FASE 7**: alertas externos, supervisor, systemd, hardening, migração Linux

## Erros conhecidos
- `npm` (sem `.cmd`) no Git Bash desta máquina chama um stub do WSL — usar `npm.cmd` (os scripts já fazem isso)
- Warning cosmético do Alembic sobre `path_separator` (não afeta nada)
- Caminho do repo tem acento (`Área de Trabalho`) e está no OneDrive — funciona, mas o recomendado continua sendo mover para `C:\dev\` (ver plano.md G14)
- Swap parser: em txs multi-hop com quote não-SOL, `quote_amount_sol` é aproximação (documentado no código)
- Ingestão por polling cobre só os top-N pares da fila (setting `ingestion_max_pairs`, atual 15)
- **Backfill de wallets deduplica por assinatura** (wallet_trades já persistida não paga `getTransaction` de novo); backfill limitado a 5 wallets × 30 sigs/ciclo

## Pool de RPC com failover (implementado)
- `RpcPool` em `integrations/solana_rpc.py`: endpoints por provedor na ordem de `SOLANA_RPC_ORDER` (`.env`: `alchemy,helius,tatum,public`); só entram provedores com key.
- Failover automático em HTTP 429/401/402/403, timeout e erro de transporte; cooldown exponencial por provedor (10s→1h; 401/403 = 1h). Erro de aplicação JSON-RPC (parâmetro inválido) NÃO faz failover — é bug do chamador.
- Estado por provedor em `/api/health` → `rpc_pool` (active, available, cooldown_s, calls/errors_today, last_error). URLs/keys nunca expostas nem logadas.
- **`getTransactionsForAddress` (Helius, transactionDetails=full)**: 1 chamada = até 100 txs completas por ~10 créditos vs 1 crédito/getTransaction. Usado no ingestor (≥10 sigs novas — abaixo disso getTransaction individual sai mais barato) e no backfill de wallets quando a Helius está disponível; fallback automático para o caminho padrão `getSignaturesForAddress`+`getTransaction` nos demais provedores. `maxSupportedTransactionVersion` precisa ser `1` (v0 rejeita tx v1). Efeito real medido: ingestão subiu de amostra de ≤8 swaps/poll para **~500 swaps/min** com páginas completas.
- Polling adaptativo no ingestor: par sem assinatura nova dobra o intervalo até 300s; com atividade volta ao base (`ingestion_poll_s`=90s). Cap de `getTransaction` por poll (8, oldest-first) no caminho não-Helius.
- **Roteamento por método**: métodos de arquivo (`getSignaturesForAddress`, `getTransaction`, `getBlock*`, `getTransactionsForAddress`) pulam endpoints `supports_archive=False`. Chainstack free NÃO cobre arquivo (403 "Archive requests are not available") — marcada `supports_archive=False`; 403 com "archive" no corpo faz o pool aprender a limitação de qualquer provedor sozinho. Chainstack carrega só chamadas de estado (getAccountInfo, getSlot...).
- Consumo medido: ~20 chamadas/min ≈ ~100-150k créditos/dia → Helius free (1M/mês) sozinha dura ~1 semana. Failover automático cobre o resto quando esgotar. Alchemy (30M CU/mês) ou endpoint GetBlock alargam a margem. Tatum (100k/mês) é só reserva.
- Timing events ficam em 0 até os mints comprados pelas wallets terem candles — depende de os pares estarem na fila de ingestão
- `pytest` exige `-p no:pytest-brownie` nesta máquina (brownie global tenta iniciar ganache); já está no `pytest.ini`
- Dois backends simultâneos ou processo zumbi seguram lock de escrita do SQLite ("database is locked") — matar PIDs extras; o WAL tolera leitores mas um writer órfão trava inserts

## Concorrência SQLite — arquitetura final (corrigido)
- `write_session()` em `app/database.py`: todas as escritas do processo passam por um `threading.RLock` global — elimina BUSY_SNAPSHOT (sessão que lia e depois escrevia tomava lock imediato que busy_timeout não cobre). Leituras continuam livres via `session_scope()`.
- `write_lock()`: mesmo lock para sessões existentes (endpoints de escrita da API).
- **Regra rígida: nenhum `await` dentro de `write_session()`/`write_lock()`** — RLock de thread atravessando await deadlocka o event loop. Security checks foram separados em `fetch_checks` (async, RPC fora do lock) + `persist_checks` (tx curta). Um script lint em Python valida a regra.
- Trabalho síncrono pesado (sklearn fit, evaluate por mint, candles, rebuild de posições/timing/grafo, persist de swaps) roda via `asyncio.to_thread` — o event loop nunca congela; endpoints respondem em ms mesmo durante treino.
- `compute_queue` tinha bug de performance real: carregava TODOS os snapshots (~250k objetos) — corrigido para join no `max(ts)` por token (~466 linhas). `/api/scanner/status` 30s+ → ~0,1s.
- Verificado ao vivo: 0 "database is locked"/tracebacks em todo o log; 194 candidatos, 70 labels acumulando; endpoints <0,2s sob workers ativos.

## Credenciais pendentes (usuário)
- **Alchemy API key** (dashboard.alchemy.com, Solana mainnet) — vira primária do pool assim que `ALCHEMY_API_KEY` for preenchida; é a peça que cobre o volume mensal
- Chainstack/OnFinality (opcional): mais uma perna de redundância
- Pump.fun API key (aprovação em developers.pump.fun), Jupiter API key (portal.jup.ag), Bitquery token
- Carteira dedicada (criar só na FASE 6)
- **Rotacionar** as keys Helius e Tatum que foram coladas no chat (estão no histórico)

## Como rodar
```
# Terminal 1 — backend
scripts\windows\start-backend.ps1      # http://127.0.0.1:8000

# Terminal 2 — frontend
scripts\windows\start-frontend.ps1     # http://localhost:5173
```
