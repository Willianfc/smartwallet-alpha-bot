# PLANO DE IMPLEMENTAÇÃO — SMARTWALLET ALPHA BOT

Documento de planejamento derivado de `scanner.md`. Contém:

1. Análise crítica do `scanner.md` (o que está bom, o que falta, o que está errado ou é arriscado).
2. Fatos verificados nas documentações oficiais (data da verificação: 2026-11-03).
3. Decisões de arquitetura e matemática, com justificativa.
4. Plano em fases com entregáveis, critérios de aceite e critérios de Go/No-Go.

> Princípio mantido: **não queremos operar muito; queremos operar somente quando os dados indicarem vantagem estatística real.** Este plano adiciona um corolário: **o sistema precisa ser capaz de concluir "não existe edge" e permanecer em PAPER indefinidamente.** Isso é um resultado válido, não uma falha.

---

## PARTE A — ANÁLISE DO `scanner.md`

### A.1 Veredito

O `scanner.md` é um **bom documento de requisitos**: escopo amplo, princípios corretos (anti-overfitting, mint como identidade, transferências ≠ trades, independência de wallets, registro de rejeições, modo REAL desarmado por padrão, chave só no backend). Ele já evita os erros mais comuns de bots de memecoin.

Porém, **não é ainda um plano executável**. Faltam:

- **Viabilidade econômica** da configuração US$2 / TP US$0,05 (custos fixos on-chain podem consumir o lucro inteiro).
- **Fonte de dados de preço histórico/OHLCV e trades granulares** — o DexScreener não fornece candles; sem isso RSI/ATR/Timing Engine/labels não existem.
- **Modelagem de latência** (copiar wallet com atraso) e **viés de seleção** de leaderboards.
- **Definição formal do evento e do label** de treinamento (o que é uma amostra, o que é "win").
- **Tamanho de amostra mínimo / poder estatístico** para declarar que existe edge.
- **Gestão de risco de portfólio** (limite de perda diária, circuit breaker, kill switch).
- **Riscos específicos da Solana**: rent de token accounts, expiração de blockhash, Token-2022 (transfer fee, freeze, hooks), MEV/sandwich.
- **Segurança da própria aplicação** (autenticação do painel, bind local, OneDrive).
- **Lista explícita de bibliotecas** (o requisito "sem libs desnecessárias" conflita com ML/assinatura se não for explicitado).
- **Ordem das fases**: coleta de dados para aprendizado precisa começar cedo; do jeito descrito, os modelos ficariam sem dados rotulados.

Detalhamento abaixo. Cada item vira tarefa no plano (Parte C).

### A.2 Lacunas críticas (bloqueiam o objetivo se não tratadas)

#### G1. Viabilidade econômica do TP de US$0,05 em posição de US$2

US$0,05 sobre US$2 = **2,5% líquido**. Custos de ida e volta (verificar valores reais em execução; abaixo ordens de grandeza):

| Custo | Natureza | Observação |
|---|---|---|
| Taxa base Solana | fixo | 5.000 lamports por assinatura, ×2 (compra+venda) |
| Priority fee | fixo/variável | depende da congestão; em memecoins pode dominar |
| Rent da ATA (token account) | fixo, **recuperável** | ~0,00204 SOL por conta SPL (maior em Token-2022). Em US$2, pode ser 10–20% da posição **imobilizada**. Só volta se a conta for **fechada** após a venda |
| Taxa do Jupiter Meta-Aggregator | % | `feeBps` retornado no `/order` (0–10 bps segundo a doc) |
| Taxa do pool/curva | % | bonding curve Pump.fun ≈ 1%+; AMMs ≈ 0,25%+ (ler do pool/rota) |
| Slippage + impacto | % | função do tamanho vs. reservas |
| Gap no stop | % | memecoins "pulam" o stop; perda realizada > SL nominal |

Consequência: o movimento bruto necessário pode ser **4–6%+** para obter 2,5% líquido. Com TP pequeno e cauda de perda grande (rug = −100%), o **win rate de equilíbrio** fica muito alto:

```
p* = (L + c) / (G + L)
G = ganho líquido no TP, L = perda líquida média no SL (incluindo gap), c = custos não cobertos
Ex.: G = 0,05; L = 0,30 (SL de 15% em US$2) → p* ≈ 85,7%
```

**O que falta no `scanner.md`:**
- Calcular `p*` para cada sinal e rejeitar se `P_calibrada_inferior < p* + margem`.
- Tratar o rent como **capital reservado** e fechar a ATA após a venda (instrução `closeAccount`), contabilizando a recuperação.
- Medir a **distribuição empírica do gap de stop** no paper/real e usá-la no EV (não o SL nominal).
- Tornar o TP configurável em **US$ ou %**, e permitir que o Quant Engine sugira o TP/SL que maximiza EV (exibindo, sem aplicar automaticamente).
- Deixar explícito: **é possível que a configuração US$2/US$0,05 seja estruturalmente inviável**. O Paper Trading deve responder isso antes de qualquer real.

#### G2. Moeda base e contabilidade (SOL × USD)

O capital é definido em US$, mas quase toda liquidez de memecoin é pareada com SOL. Opções:

| Opção | Prós | Contras |
|---|---|---|
| Manter capital em SOL | 1 hop, menos custo | PnL em USD mistura variação do SOL |
| Manter em USDC | contabilidade limpa | rota USDC→SOL→token adiciona custo em cada trade |

**Decisão:** capital operacional em **SOL**, contabilidade dupla (SOL e USD). PnL decomposto em:
`PnL_total_USD = PnL_trade (em SOL × preço SOL na saída) + efeito_cambial_SOL`.
O limite de US$20 é verificado em USD com preço SOL atualizado; se o SOL valorizar, **não** se expande o capital automaticamente (regra "não aumentar capital").

#### G3. Dados históricos de preço e trades (o maior buraco técnico)

Verificado: a API pública do DexScreener fornece pares, tokens, perfis, boosts, ordens pagas, busca e metas — **não fornece candles/OHLCV nem lista de trades**. Os limites são 60 req/min (perfis/boosts/metas) e 300 req/min (pares/tokens, conforme doc).

Sem trades granulares **não é possível**: candles, RSI/ATR/Bollinger, VWAP, compradores únicos, distribuição de tamanho de ordens, wash trading, preço +1/3/5/10/15/30/60 min após compra de wallet, labels de TP-antes-de-SL.

**Decisão — camada de dados de trades como fundação:**
1. **Fonte primária on-chain própria:** `logsSubscribe`/`transactionSubscribe` (WebSocket RPC) nos programas relevantes (Pump.fun bonding curve, PumpSwap, Raydium, Meteora, Orca) + decodificação dos eventos de swap → tabela `dex_swaps` (tick-level). Exige RPC com WebSocket confiável (Helius/QuickNode/Triton etc.; RPC público é insuficiente).
2. **Helius** (Enhanced Transactions / webhooks): histórico parseado de swaps por wallet — principal fonte para reconstruir trades de wallets e backfill.
3. **Bitquery**: histórico e streams de DEX/Pump.fun; usar quando o plano contratado permitir (custo por pontos).
4. **GeckoTerminal API pública** (OHLCV por pool): fallback para candles quando não houver ticks próprios — verificar limites na implementação.
5. Candles são **construídos a partir de `dex_swaps`** (fonte canônica), não copiados de terceiros quando houver ticks.

#### G4. Latência e viés de copy-trading

- O sistema **nunca** entra no preço da wallet; entra em `t_detecção + latência_execução`. Todo backtest/label deve usar o **preço executável no momento em que nós poderíamos ter entrado**, não o preço da wallet.
- Medir e registrar: `lag_detecção = t_detectado − block_time_da_compra`, `lag_execução`, e o **custo da latência** (retorno perdido entre a compra da wallet e a nossa).
- O Timing Engine deve estimar a curva `E[retorno | atraso d]` — se o edge some em 5 s e detectamos em 20 s, não há trade.

#### G5. Viés de seleção nos leaderboards (winner's curse / survivorship)

Leaderboards mostram sobreviventes de um período. Com milhares de wallets aleatórias, algumas terão PnL alto por sorte. Falta no `scanner.md`:
- **Teste de persistência de skill:** correlação de rank (Spearman) entre a performance da wallet no período t e em t+1, out-of-sample. Se não persistir, o Trader Score não tem valor preditivo — e o sistema deve dizer isso.
- Ranking por **limite inferior de confiança** (posterior), não pela média.
- Correção para **testes múltiplos** (Benjamini–Hochberg) ao declarar wallets "significativamente lucrativas".

#### G6. Wallets que não são copiáveis

Excluir/etiquetar antes de ranquear: bots de sniping no bloco 0, bundlers, sandwich/MEV bots, arbitradores, market makers, wallets do deployer, wallets de exchanges. Critérios: trades no mesmo slot da criação, holds de segundos, alta frequência, padrões buy-sell no mesmo bloco, financiamento comum com o deployer.

Risco adicional: wallets conhecidas podem **usar copiadores como liquidez de saída**. Medir: "quanto a wallet vende nos N minutos após compradores seguirem". A Pump.fun API tem a rota `GET /callout/{calloutId}/tailers` (wallets que seguiram um callout), útil para estudar esse efeito.

#### G7. Fatos da Pump.fun API (verificado)

- Base `https://api.pump.fun/v1`, Bearer `pf_live_…`, **exige aprovação** em developers.pump.fun; key só server-side (key vista no browser é revogada).
- Limite padrão: **2 req/s, bucket 120, 50.000 req/dia UTC**; headers `X-RateLimit-*`.
- 6 scopes / 67 rotas. Relevantes:
  - `leaderboards.read`: `GET /pnl-leaderboard`, `/pnl-leaderboard/positions`, **`/pnl-leaderboard/top-trader-trades/{mint}`** (trades de top-50 em um mint — insumo direto do Match Engine).
  - `positions.read`: `GET /user-trades/{id}`, `/user-positions/{userId}`, `/user-portfolio/{userId}`, `/mint-positions/{mint}`, `/portfolio-summary`.
  - `profiles.read`: `GET /users/{id}`, `/profiles/verified`.
- **Não** fornece stream de novos lançamentos/bonding curve → isso vem do on-chain (G3).
- PnL da Pump.fun é **dado de terceiro**: usar como prior/descoberta; o PnL oficial do nosso sistema é o reconstruído por nós a partir de swaps.

#### G8. Jupiter Swap API V2 (verificado) e implicações

- Base `https://api.jup.ag/swap/v2`. Dois caminhos:
  - **Meta-Aggregator** `GET /order` + `POST /execute`: melhor preço (Metis, JupiterZ RFQ, Dflow, OKX), landing gerenciado, tem `feeBps`.
  - **Router** `GET /build` + envio próprio/`/submit`: instruções cruas, sem taxa Jupiter, controle total (permite adicionar `closeAccount`, controlar compute units/priority fee).
- Sem API key: **0,5 req/s**; produção exige `x-api-key` (Portal Jupiter).
- **Decisão:** usar Meta-Aggregator como padrão (simplicidade + landing); Router como alternativa configurável quando for necessário fechar ATA na mesma transação ou controlar fees. Ambos atrás de uma interface `SwapExecutor`.
- Antes de comprar: **cotar a venda** (round-trip quote: SOL→token e token→SOL com a quantidade esperada). Se a rota de saída não existir ou o impacto de saída for alto → rejeitar ("não entrar sem possibilidade de saída").

#### G9. Riscos de token específicos da Solana (faltam no checklist de segurança)

- `mintAuthority` ativa (inflação), `freezeAuthority` ativa (pode congelar nossa conta → honeypot).
- **Token-2022 extensions:** `TransferFeeConfig` (taxa oculta na venda), `TransferHook` (lógica arbitrária), `PermanentDelegate` (pode tirar tokens), `DefaultAccountState=Frozen`, `NonTransferable`, `ConfidentialTransfer`. Qualquer uma dessas sem whitelist → **veto**.
- Metadata mutável (troca de nome/símbolo para golpe).
- LP: queimada / travada / em posse do deployer; para bonding curve, % da curva concluída e estado de migração.
- **Simulação de venda** (`simulateTransaction` da venda montada) antes de comprar, quando a rota permitir.

#### G10. Definição formal de evento, label e amostra

Sem isto, "P(TP antes de SL)" não é treinável. Falta definir:
- **Unidade de amostra:** um *candidate event* = (mint, t_decisão) gerado quando o scanner avalia um token com ≥1 smart wallet recente. Todos os candidatos são gravados (aprovados **e rejeitados**), senão há viés de seleção nos dados de treino.
- **Label (triple-barrier, López de Prado):** a partir do **preço executável** em `t_decisão + latência`, com barreira superior = preço de TP líquido, inferior = SL líquido (com custos), vertical = horizonte H. Classes: `TP`, `SL`, `TIMEOUT` (+ retorno no timeout).
- **Sem lookahead:** features só com dados com `timestamp ≤ t_decisão` (coluna `as_of` em toda feature).

#### G11. Poder estatístico e critério de Go/No-Go

Edge pequeno exige muitas amostras. Para distinguir win rate de 88% vs. p* = 86% com 95% de confiança precisa-se de **centenas** de trades. Falta:
- Calcular, para os parâmetros vigentes, o **n mínimo** (aproximação normal ou Beta posterior) e exibir no Quant Lab: "faltam N trades para conclusão".
- **Teste sequencial** (SPRT ou posterior Bayesiana com regra de parada) para decidir se o paper tem EV > 0.
- **Deflated Sharpe Ratio** / correção por número de configurações testadas (evitar "achar" edge testando 200 combinações de thresholds).
- Regra: **REAL só é liberado** se o limite inferior do IC 90% do EV líquido por trade, out-of-sample em paper, for > 0 (critério na Parte C, Fase 6).

#### G12. Gestão de risco de portfólio (ausente)

Adicionar ao Risk Engine (todos configuráveis, todos aplicados no backend):
- Perda máxima diária (ex.: US$2) e semanal (ex.: US$5) → pausa automática de novas entradas.
- Máximo de perdas consecutivas (ex.: 3) → pausa + exige reativação manual.
- Drawdown máximo do capital autorizado (ex.: 25% de US$20) → **kill switch** (para o modo REAL, mantém só monitoramento/saída).
- Máximo de trades por dia; cooldown por token após saída; uma posição por mint.
- Blacklist de mints e deployers; whitelist opcional.
- Reserva mínima de SOL para fees + rents (bloqueia entradas abaixo dela).
- **Dados obsoletos** (staleness) por fonte → bloqueio de entradas (regra 18 do `scanner.md`, agora com thresholds definidos).
- Saúde do RPC (slot lag, erro rate) → bloqueio de entradas.
- **Kill switch manual** no painel e via arquivo/endpoint local (funciona mesmo com UI quebrada).

#### G13. Robustez operacional da execução Solana

- **Blockhash/expiração:** retry só é seguro quando `blockHeight atual > lastValidBlockHeight` da tx original **e** a assinatura não for encontrada (`getSignatureStatuses` com `searchTransactionHistory`). Antes disso, reenviar a **mesma** tx assinada (mesma assinatura = idempotente on-chain), nunca uma nova.
- Níveis de commitment: considerar posição aberta em `confirmed`, contabilidade final em `finalized`.
- Quantidade recebida real = diferença de `preTokenBalances/postTokenBalances` da tx, não a cotação.
- Reconciliação no boot: comparar posições internas × saldos on-chain da wallet (`getTokenAccountsByOwner`); divergência → `risk_event` + bloqueio do mint.
- **Proteção quando o backend cai:** não existe stop on-chain nativo para swap spot. Documentar o risco. Avaliar (opcional) Jupiter Trigger API como TP protetivo; supervisão de processo (serviço Windows/systemd) com restart automático e reconciliação no boot.

#### G14. Segurança da aplicação (ausente)

- Backend com bind em `127.0.0.1` por padrão; CORS restrito à origem do frontend.
- **Autenticação do painel** (token local em `.env`, enviado como header); obrigatória para endpoints de escrita.
- "ARMAR EXECUÇÃO REAL" exige: token + frase digitada + `ENABLE_REAL_TRADING=true` + checagens de saldo/limites; estado armado só em memória (desarma no restart, como pede o requisito).
- `audit_log` de toda alteração de configuração e de toda ação manual.
- Segredos **somente** em `.env`/arquivo de segredo; tabela `settings` nunca guarda segredos; a UI mostra apenas "configurado / não configurado".
- **O projeto está dentro do OneDrive.** Isso é um problema real:
  - Keypair e `.env` seriam sincronizados para a nuvem.
  - SQLite em WAL dentro de pasta sincronizada pode corromper ou gerar conflitos de arquivo.
  - Caminho com acento/espaço (`Área de Trabalho`) quebra algumas ferramentas.
  - **Decisão:** `DATA_DIR` e `SECRETS_DIR` configuráveis, por padrão **fora** do OneDrive (ex.: `C:\swab-data` no Windows, `/var/lib/swab` no Linux). Recomenda-se mover o repositório para um caminho sem OneDrive (ex.: `C:\dev\scanner-dex-novo`).

#### G15. Bibliotecas necessárias (explicitar para não violar "sem libs desnecessárias")

Backend (cada uma justificada):

| Lib | Por quê |
|---|---|
| fastapi, uvicorn[standard] | API + WebSocket |
| sqlalchemy ≥ 2, alembic | ORM/migrations (obrigatórios) |
| pydantic, pydantic-settings | schemas e config via env |
| httpx | HTTP async (obrigatório) |
| websockets | streams RPC/Bitquery |
| numpy, scipy | estatística, distribuições Beta, bootstrap, otimização |
| scikit-learn | Logistic Regression, HistGradientBoosting, Random Forest, isotonic calibration, métricas |
| solders | Keypair, Pubkey, VersionedTransaction, assinatura (Rust, rápido) |
| pytest, pytest-asyncio | testes |

Não usar pandas, LightGBM, XGBoost, TA-Lib, Celery, Redis: desnecessários para o volume previsto (numpy + sklearn cobrem). Mocks HTTP com `httpx.MockTransport` (embutido).

Frontend: react, react-dom, typescript, vite, tailwindcss, lucide-react, recharts, **react-router-dom** (10 telas com URLs/deep-link de wallet). Grafo de wallets desenhado em SVG próprio (sem lib de grafos).

#### G16. Arquitetura de processos e SQLite

- SQLite tem **um escritor por vez**. Decisão: um processo backend com tarefas asyncio (scanner, market updater, wallet monitor, position monitor, reconciler, trainer agendado) e uma **fila de escrita** única (batch commits), `busy_timeout` configurado, `PRAGMA journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`.
- Treinamento de modelos (CPU-bound) roda em `ProcessPoolExecutor`, lendo snapshot dos dados, para não travar o event loop.
- **Position monitor** é tarefa independente, com prioridade e budget de API reservado; continua ativo com scanner pausado.
- Backup com a **API de backup online do SQLite** (`sqlite3.Connection.backup`), não cópia de arquivo com WAL aberto; rotação diária/semanal; teste de restauração.
- Docker: volume **nomeado** para o banco (bind mount Windows + WAL é frágil).
- Windows: `asyncio` com ProactorEventLoop (padrão); não depender de `uvloop`.

### A.3 Lacunas médias (qualidade/precisão)

- **G17. Método de custo das posições de wallets:** definir custo médio ponderado por "ciclo de posição" (abre de saldo ~0, fecha ao voltar a ~0 / dust). Vendas parciais realizam PnL proporcional. Tokens recebidos por transferência/airdrop → custo **desconhecido**, posição marcada `cost_basis_unknown` e excluída de win rate/ROI.
- **G18. Taxonomia de "categoria de token"** (o `scanner.md` pede performance por categoria, mas não define): origem (bonding curve / migrado / AMM nativo), faixa de idade, faixa de market cap, faixa de liquidez, meta/narrativa (DexScreener `metas`), quando disponível.
- **G19. "Estratégia recorrente" de wallet:** clusterizar wallets por vetor comportamental (idade do token na entrada, holding time, tamanho, mcap na entrada, frequência, % de trades em bonding curve) com k-means sobre features padronizadas; k escolhido por silhouette. Rótulos legíveis: "sniper de lançamento", "pós-migração", "swing de horas" etc.
- **G20. Regime de mercado:** o `scanner.md` cita "regime detection" sem definir. Ver Parte B.
- **G21. Dados faltantes:** toda métrica tem estado `known/unknown/insufficient_sample`; a UI mostra "—" com tooltip do motivo. Nada de zero como padrão.
- **G22. Retenção e volume:** estimar crescimento (`dex_swaps` pode crescer GBs/semana se ingerir tudo). Ingerir ticks **apenas** de tokens na fila de prioridade + de wallets monitoradas; retenção de ticks crus configurável (ex.: 30 dias) com candles 1m preservados para treino/auditoria.
- **G23. Sincronia de relógio:** todos os tempos de evento usam `block_time`/slot on-chain; relógio local só para latência (verificar NTP no health check).
- **G24. Alertas externos:** opcional, adaptador para Telegram/Discord webhook (desligado por padrão).
- **G25. Exportação fiscal:** export CSV de todas as operações reais (data UTC, mint, quantidade, custo em SOL e USD, taxas, assinatura). Consultar contador sobre obrigações locais.
- **G26. Termos de uso das APIs:** respeitar ToS (Pump.fun: key server-side, limites; DexScreener: limites). Nenhum scraping de rotas não documentadas.
- **G27. Testes de frontend:** sem lib extra; validar via `tsc --noEmit` + build; testes de lógica de formatação, se necessários, ficam no backend (os números já chegam calculados).

### A.4 Pontos do `scanner.md` que recomendo ajustar

1. **Ordem das fases:** o coletor de dados (ticks, eventos de wallet, candidatos) deve rodar desde a Fase 2 e **o paper trading desde a Fase 4**, porque o aprendizado (Fase 5) precisa de semanas de dados rotulados forward. Backfill histórico é caro (créditos Bitquery/Helius).
2. **"Signal Score 0–100" não deve decidir a compra.** A decisão vem de gates + EV calibrado com limite inferior. O Signal Score é uma visualização monotônica da mesma informação.
3. **Exemplo "Probabilidade estimada de TP: 74%"** — sempre exibir com intervalo (ex.: 74% [61–83%]) e com o `p*` necessário ao lado. Com TP de US$0,05, 74% provavelmente seria **rejeitado**.
4. **Coin Score com pesos fixos** — manter como hipótese inicial, mas com caminho explícito para pesos aprendidos (coeficientes do modelo) após validação.
5. **Lambda por trader:** a maioria das wallets terá poucos eventos; lambda individual só com shrinkage hierárquico (Parte B.5).
6. **Gradient Boosting/Random Forest** só são treinados quando `n_eventos_rotulados` ≥ limiar (ex.: 500); antes disso, modelos de baixa variância (Beta-Binomial, logística regularizada). Evita overfitting com amostra pequena.

---

## PARTE B — DECISÕES MATEMÁTICAS

Notação: `r` = retorno líquido; `n` = amostras; LCB = lower confidence/credible bound.

### B.1 Normalização de features
- Transformar features com caudas pesadas (liquidez, volume, mcap) em `log1p`.
- Escala robusta por coorte (faixa de idade do token): `z = (x − mediana) / (1,4826·MAD)`, clip em ±5.
- Sub-scores 0–100 via percentil empírico na coorte (janela móvel), o que é estável e interpretável.

### B.2 Coin Analysis Engine
1. **Gates de veto (antes de qualquer score):** autoridades (mint/freeze), extensões Token-2022 perigosas, sem rota de venda, impacto de saída > limite, liquidez < mínima, concentração top-10 (excluindo pools/curva/queimado) > limite, deployer com histórico de rug, dados obsoletos. Vetos geram `reason_code`.
2. **Indicadores** sobre candles construídos de ticks: RSI(14) de Wilder, EMA/SMA, VWAP (Σp·v/Σv), ATR de Wilder, Bollinger (20, 2σ), retornos log em 1/5/15/60 min, volatilidade realizada (desvio de retornos log de 1 min, anualização desnecessária — usar por hora), volume relativo (vol_janela / mediana histórica), aceleração de volume (diferença de EMAs de volume), buy/sell ratio por **contagem**, por **volume** e por **wallets únicas**.
3. **Microestrutura:**
   - Impacto/slippage em AMM produto constante: `impacto = Δx / (x + Δx)`; bonding curve Pump.fun com reservas virtuais pela mesma fórmula sobre reservas virtuais. A **cotação Jupiter** para o tamanho real é a verdade final; o modelo é usado para tamanhos hipotéticos e para validar a cotação.
   - Spread estimado: diferença entre cotação de compra e de venda round-trip no mesmo tamanho.
   - Concentração do fluxo: índice de Herfindahl–Hirschman (HHI) do volume por wallet numa janela; `N_eff = 1/HHI`.
   - Sequências: comprimento de runs de compras/vendas; teste de runs (Wald–Wolfowitz) para detectar fluxo não aleatório.
4. **Wash trading (score 0–1):** wallets que compram e vendem o mesmo token em janela curta com saldo ~0; volume/wallets únicas anormal; tamanhos repetidos idênticos; fluxo circular entre wallets do mesmo cluster (B.6); razão volume/variação de holders.
5. **Segurança/distribuição:** Gini e HHI dos holders (excluindo contas de programa conhecidas), % do deployer e de wallets financiadas pelo deployer, % comprado no bloco/slots de criação (sniping), histórico do deployer (tokens anteriores e destino).
6. **Coin Score** = 100 × média ponderada dos sub-scores (pesos iniciais em config, marcados como hipótese). Fase 5: substituir/validar pesos com coeficientes de logística regularizada treinada walk-forward; registrar qual conjunto de pesos foi usado.

### B.3 Reconstrução de trades e PnL das wallets
- Fonte: swaps parseados (Helius/Bitquery/Pump.fun/decodificação própria). Um swap = variação de saldo do token ↔ variação de SOL/USDC **na mesma transação**, via instrução de programa de DEX/curva. Transferências SPL sem instrução de swap **não** são trades.
- Custo: custo médio ponderado por ciclo de posição; fees da tx (`meta.fee`) atribuídas ao trade.
- PnL realizado em SOL e USD (preço SOL no `block_time`). PnL não realizado = valor **executável** estimado (preço × quantidade × (1 − impacto de saída)), não preço de tela.
- Métricas por ciclo fechado: ROI, win (r > 0 líquido), lucro/perda média, profit factor (Σganhos/|Σperdas|), expectancy, holding time, MDD da curva de equity da wallet.
- **Robustez a outliers:** expectancy com média **winsorizada** (p5–p95) e média aparada; métrica de concentração `share_top1 = max(PnL_i)/ΣPnL_positivos`; se > 50%, penalidade no score.

### B.4 Trader Score (bayesiano, conservador)
1. **Win rate:** Beta-Binomial com prior empírico (empirical Bayes) ajustado na população de wallets por método dos momentos: posterior `Beta(α₀ + w, β₀ + l)`; usar o quantil 10% (LCB).
2. **Expectancy:** modelo normal-normal hierárquico em retornos winsorizados: `μ̂_i = B·μ_pop + (1−B)·x̄_i`, com `B = σ²/n_i / (σ²/n_i + τ²)` (shrinkage de James–Stein/EB). LCB = `μ̂_i − z·se_i`.
3. **Consistência:** fração de semanas positivas com posterior Beta; e desvio dos retornos semanais.
4. **Drawdown:** MDD relativo da curva de equity; penalidade.
5. **Recência:** métricas em 7/30/90 dias com pesos de decaimento exponencial (half-life configurável).
6. **Timing:** de B.5.
7. **Score** = 100 × Φ(combinação linear padronizada dos LCBs e penalidades) — pesos iniciais como hipótese; validação: o score precisa ter **correlação de rank positiva e significativa** com a performance out-of-sample da wallet no período seguinte (teste de persistência, G5). Se não tiver, o painel indica "Trader Score sem poder preditivo comprovado".
8. Mínimo de trades fechados para entrar no ranking (ex.: 20) — abaixo disso, wallet fica em "observação".

### B.5 Timing Engine e decaimento
- Para cada compra de wallet monitorada: preço executável antes, no momento, e em +1/3/5/10/15/30/60 min (de candles/ticks), retorno, MFE/MAE (excursão máxima favorável/adversa), tempo até pico, tempo até stop hipotético.
- **Excesso de retorno**: retorno da janela pós-compra menos drift pré-compra do próprio token (evita premiar quem só compra o que já subia) e menos retorno médio da coorte no mesmo intervalo.
- **Timing Score** = posterior de P(excesso_5min > custo_roundtrip) (Beta) + média encolhida do excesso (normal-normal).
- **Lambda:** estimar a curva de valor do sinal em função do atraso `d` em que nós o observamos: `E[r_excesso | d] ≈ A·e^{−λd}`. Ajuste por mínimos quadrados não-lineares (scipy) em dados agregados por faixas de `d`.
  - λ global (população) + λ por trader com shrinkage hierárquico: `λ_i = (n_i·λ̂_i + k·λ_global)/(n_i + k)`, k escolhido por validação cruzada temporal; restrição `λ ∈ [λ_min, λ_max]`.
  - Peso de uma compra observada há `t` segundos: `W(t) = exp(−λ_i·t)`; abaixo de `W_min` a compra deixa de contar.

### B.6 Wallet Intelligence / independência
- **Co-compra:** para pares de wallets, contar compras do mesmo mint dentro de Δt. Comparar com **modelo nulo** (permutação dos tempos dentro de cada token) → z-score/p-valor; só arestas significativas (BH-FDR) entram no grafo.
- **Similaridade de portfólio:** Jaccard dos conjuntos de mints.
- **Lead-lag:** fração de vezes que A compra antes de B no mesmo mint (com teste binomial vs 50%) → detecta copiadores.
- **Financiamento:** transferências de SOL de um funder comum (evidência forte, nunca prova de mesma pessoa — rotulado como "relação de financiamento").
- **Clusters:** componentes conexas/Louvain simplificado implementado em Python puro sobre arestas significativas (sem lib nova); tamanho pequeno torna isso viável.
- **Número efetivo de confirmações independentes:** com pesos `w` (Trader Score × W(t)) e matriz de correlação de comportamento `R` (derivada das arestas, R_ii = 1):
  `N_eff = (1ᵀw)² / (wᵀ R w)`. Três wallets do mesmo cluster ≈ 1 confirmação. O gate do Match Engine usa `N_eff`, não a contagem bruta.
- **Independence score** de um par = `1 − ρ_ij`.

### B.7 Match Engine (decisão)
Pipeline em camadas — cada camada pode rejeitar com motivo:
1. **Gates do token** (B.2) e **gates de risco** (G12).
2. **Gate de confirmação:** `N_eff ≥ N_min` de wallets com Trader Score ≥ limiar e `W(t) ≥ W_min`.
3. **Gate de executabilidade:** cotação round-trip, impacto de entrada+saída, custo total ≤ fração do TP.
4. **Modelo de probabilidade** (B.8) → `p_TP, p_SL, p_TO` calibradas + intervalo.
5. **EV líquido:**
   `EV = p_TP·G − p_SL·L_emp + p_TO·E[r | TO] − custos_não_incluídos`,
   onde `L_emp` usa a distribuição empírica do gap de stop.
6. **Regra de autorização:** `LCB_90%(EV) > margem_mínima` **e** `LCB(p_TP) > p*`.
7. **Estados:** `OPPORTUNITY` (passou gates de token) → `WATCHLIST` (falta confirmação) → `MATCH_CONFIRMED` (confirmação ok) → `ENTRY_AUTHORIZED` (EV ok e risco ok) ou `ENTRY_REJECTED` (com lista de `reason_codes`). Tudo persistido.
8. **Signal Score** = 100 × posição de `LCB(EV)` normalizada — apenas exibição.
9. **Contribuição incremental (ablação):** modelos treinados com (a) só token, (b) só wallets, (c) token+wallets, (d) +timing, (e) +independência. Comparar log loss/Brier e EV out-of-sample com bootstrap pareado. Isso responde diretamente a pergunta central do projeto.

**Cold start:** sem modelo calibrado, o sistema só opera em PAPER e marca as probabilidades como `uncalibrated_prior` (prior Beta a partir do histórico disponível do próprio scanner). O modo REAL bloqueia decisões de modelos não aprovados.

### B.8 Quant Engine — modelos
- Alvo multiclasse triple-barrier (`TP/SL/TO`).
- **Baselines:** (1) frequência histórica (Beta-Binomial); (2) entrada aleatória nos mesmos tokens/horários; (3) "comprar quando smart wallet compra" sem filtros.
- **Modelos:** Regressão logística multinomial regularizada (L2, padrão); `HistGradientBoostingClassifier` (quando n ≥ limiar); `RandomForest` como comparação; **ensemble** por média de probabilidades calibradas se melhorar log loss OOS.
- **Calibração:** isotônica (n grande) ou Platt/sigmoid (n pequeno) em fold temporal separado; métricas Brier, log loss, ECE, curva de confiabilidade.
- **Incerteza:** bootstrap dos modelos (B reamostragens em blocos temporais) → intervalo de `p` e de EV.
- **Validação:** walk-forward com **purging + embargo** (embargo ≥ horizonte H, porque labels sobrepostos vazam); nunca avaliar nos dados de treino.
- **Importância:** permutation importance no OOS; ablação (B.7.9).
- **Significância:** bootstrap do EV OOS; teste vs baseline; Benjamini–Hochberg para múltiplas configurações; Deflated Sharpe para estratégias.
- **Drift:** PSI (Population Stability Index) por feature; Brier móvel vs Brier de validação; alerta quando exceder limiar → modelo vai para "requer revalidação" (não troca sozinho).
- **Versionamento:** `model_versions` com hash dos dados, features, hiperparâmetros, métricas OOS, status (`candidate/approved/retired`). Promoção a `approved` só manual no painel.

### B.9 Sizing e capital
- Tamanho final = `min(fixo US$2, Kelly fracionário, risk-based, liquidity-based, capital livre − reservas)`.
- **Kelly binário** com probabilidade conservadora: `f* = (b·p_LCB − q_LCB)/b`, `b = G/L_emp`; usar 0,25·f*. Se `f* ≤ 0` → rejeita (funciona como veto).
- **Risk-based:** `tamanho = risco_máx_por_trade / (perda_esperada_no_SL por US$)`.
- **Liquidity-based:** maior tamanho cujo impacto round-trip ≤ X bps (busca binária sobre o modelo de impacto, confirmada por cotação).
- Reservas: SOL para fees + rents de ATA das posições possíveis + buffer.
- Monte Carlo (bootstrap de sequências de trades do paper) → distribuição de drawdown e **risco de ruína** dos US$20; exibido no Quant Lab.

### B.10 TP/SL
- **TP líquido:** preço tal que valor de saída executável − custos = custo de entrada + US$0,05:
  `P_TP = (C_in + 0,05 + F_fix_out − R_rent_recuperado) / (Q·(1 − f_pool − f_jup − s_out))`
  (Q = quantidade efetivamente recebida, lida da tx).
- **SL:** em múltiplos de ATR/volatilidade realizada (k configurável), limitado por perda máxima em US$; validado contra `p*` (se o SL torna `p*` inalcançável, rejeita a entrada).
- **Trailing stop** opcional (ativa após X% de lucro), **time stop** (horizonte H), **liquidity emergency exit** (queda de liquidez > Y% ou retirada de LP), **risk-based exit** (veto de segurança novo surgiu, cluster vendendo, smart wallets saindo).
- Antes de vender: cotar; se impacto > limite e não for emergência, aguardar com retries temporizados; em emergência, vender com slippage máximo de emergência configurado.

### B.11 Regime de mercado
Features de mercado: tendência/vol do SOL, número de lançamentos/hora, volume agregado de memecoins, taxa de migração de bonding curve, taxa de rugs observada. Regime por percentis móveis (baixo/normal/alto) — simples e auditável; regimes entram como features e como gate opcional (ex.: bloquear em regime de alto risco). HMM fica como evolução futura se demonstrar ganho OOS.

---

## PARTE C — PLANO DE EXECUÇÃO

### C.1 Estrutura do repositório

```
scanner-dex-novo/
  backend/
    app/
      main.py                 # FastAPI app, lifespan inicia workers
      config.py               # pydantic-settings, paths via pathlib, DATA_DIR/SECRETS_DIR
      database.py             # engine SQLite, PRAGMAs, sessão, fila de escrita
      api/                    # routers REST + websocket (/ws/events)
      core/                   # logging central, erros, tempo UTC, ids, idempotência
      models/                 # SQLAlchemy ORM
      schemas/                # Pydantic
      repositories/
      services/
      integrations/
        base.py               # interface de adapter, rate limiter token-bucket, cache TTL, retry/backoff, circuit breaker
        dexscreener/  pumpfun/  bitquery/  solana/  helius/  jupiter/  rugcheck/  geckoterminal/
      ingestion/              # decodificadores de swaps on-chain, normalização para dex_swaps
      scanner/                # discovery, fila de prioridade, market updater
      coin_engine/
      wallet_engine/          # reconstrução de posições, métricas, trader score, rankings
      wallet_intel/           # grafo, clusters, independência
      timing_engine/
      match_engine/
      quant_engine/           # estatística, bayes, kelly, monte carlo, métricas de performance
      learning/               # feature store, labels triple-barrier, treino, calibração, drift, registry
      backtesting/            # replay de eventos, walk-forward
      risk_engine/            # gates, limites, circuit breakers, kill switch
      execution/              # SwapExecutor (paper/real), state machine, reconciliação
      portfolio/
      monitoring/             # health checks, métricas de API budget, alertas
      workers/                # loops asyncio supervisionados
    migrations/               # Alembic
    tests/  (unit/, integration/, fixtures/)
    requirements.txt
    alembic.ini
  frontend/
    src/ (pages/, components/, api/, hooks/, lib/)
    package.json, vite.config.ts, tailwind config
  scripts/
    windows/ install.ps1, start.ps1, backup.ps1, (start.bat wrappers)
    linux/   install.sh, start.sh, backup.sh, swab.service (systemd)
  Dockerfile, docker-compose.yml
  .env.example, .gitignore, README.md, PROJECT_STATUS.md, plano.md, scanner.md
```

### C.2 Banco de dados (tabelas)

Todas as do `scanner.md` **mais** as que faltavam:

| Nova tabela | Motivo |
|---|---|
| `dex_swaps` | ticks de swap on-chain (fonte de candles, labels, wash trading). Unique `(signature, ix_index)` |
| `token_security_checks` | resultado de cada verificação (própria e de terceiros) com `source`, `as_of` |
| `deployers` | histórico de criadores e seus tokens |
| `wallet_labels` | bot/sniper/MEV/deployer/exchange/manual + evidência |
| `wallet_watchlist` | lista de observação (requisito do §6, sem tabela no §17) |
| `wallet_timing_events` | compra de wallet + preços forward + MFE/MAE (§8) |
| `wallet_funding_edges` | transferências de financiamento SOL (evidência de relação) |
| `candidate_events` | toda avaliação do Match Engine (aprovada e rejeitada) |
| `signal_reasons` | reason codes por sinal/candidato |
| `match_wallets` | N:N entre match e wallets confirmadoras, com peso e W(t) |
| `labels` | resultado triple-barrier por candidato (TP/SL/TO, retorno, tempo) |
| `feature_definitions` | versão e definição de cada feature |
| `token_blacklist` / `deployer_blacklist` | |
| `idempotency_keys` | |
| `audit_log` | mudanças de config e ações manuais |
| `alerts` | alertas exibidos/enviados |
| `api_budget` | consumo por integração/janela |
| `regimes` | estado de regime por tempo |

Convenções: PK inteira + chaves naturais únicas (mint, address, signature); timestamps UTC em `INTEGER` epoch ms (ordenação/índices rápidos) com conversão na API; valores monetários em **inteiros** (lamports, unidades base do token) + `REAL` derivado para análise; índices compostos `(mint, ts)`, `(wallet, ts)`, `(status, ts)`.

### C.3 Fases

Cada fase termina com: testes passando, sistema executável, `PROJECT_STATUS.md` atualizado.

---

#### FASE 1 — Fundação
**Entregas**
- Estrutura acima; `config.py` com `DATA_DIR`/`SECRETS_DIR` fora do repo; `.env.example` completo; `.gitignore` (inclui `.env`, `*.db*`, `secrets/`, `keypair*.json`).
- SQLite com PRAGMAs (WAL, FK, busy_timeout, synchronous NORMAL); Alembic com migration inicial de **todas** as tabelas (C.2).
- Logging central estruturado (JSON) → arquivo rotativo + `system_logs`; filtro que mascara padrões de segredo (base58 de 64 bytes, `pf_live_`, chaves de API).
- Health checks: `/api/health` (processo, DB, disco, relógio, cada integração: `not_configured / ok / degraded / down`).
- Auth por token local; bind 127.0.0.1; CORS restrito.
- `settings` (não-secretos) editáveis com `audit_log`; endpoint que informa quais segredos estão configurados (booleanos).
- Backup automático (API online do SQLite) com rotação + script manual + teste de restauração.
- Frontend: layout, roteamento das 10 telas, tela Settings e Logs funcionais, demais telas com **estado vazio explícito** ("integração não configurada" / "sem dados").
- Scripts Windows (PowerShell) e Linux (bash) de instalação e start; Dockerfile + compose (volume nomeado).

**Aceite:** `pytest` ok; `npm run build` e `tsc` ok; app sobe em Windows com um comando; health mostra integrações não configuradas corretamente.

---

#### FASE 2 — Dados e Scanner
**Entregas**
- `integrations/base.py`: token-bucket por integração (limites da doc: DexScreener 60/300 rpm; Pump.fun 2 rps + 50k/dia lendo `X-RateLimit-*`; Jupiter 0,5 rps sem key), cache TTL, retry exponencial com jitter, circuit breaker, registro em `api_events`.
- Adapters: DexScreener (pares, tokens em lote de até 30 endereços, perfis/boosts/takeovers como fontes de descoberta), Pump.fun (leaderboards, user-trades, positions, top-trader-trades), Bitquery (GraphQL + subscriptions, paginação, reconexão), Solana RPC (HTTP + WS), Helius (parsed tx/webhooks), RugCheck, GeckoTerminal (OHLCV fallback).
- **Ingestão on-chain:** subscription nos programas de DEX/curva; decodificador de swaps → `dex_swaps`; detecção de criação de token e de migração.
- Construção de candles 1m/5m a partir de `dex_swaps`.
- Scanner: discovery (60 s), market updater (10–30 s) para prioridade, fila de prioridade (score de prioridade = f(atividade recente, smart wallets, posição aberta)), persistência de `tokens`, `token_pairs`, `token_snapshots`.
- Retenção configurável.
- Testes de adapters com `httpx.MockTransport` + fixtures gravadas de respostas reais; testes de integração read-only marcados (`-m live`), pulados sem credenciais.

**Aceite:** scanner rodando 24 h sem estourar limites; candles reconstruídos batem com fonte externa dentro de tolerância; nenhuma duplicidade (`signature` única).

---

#### FASE 3 — Wallet Engine, Timing e Intelligence
**Entregas**
- Descoberta de wallets: leaderboards Pump.fun, top-trader-trades por mint, compradores precoces dos tokens que performaram (do próprio `dex_swaps`), manual.
- Rotulagem de bots/snipers/MEV/deployers (G6).
- Reconstrução de ciclos de posição e métricas (B.3); estados `unknown`.
- Trader Score bayesiano (B.4); rankings geral/7/30/90/categoria/mcap/estratégia/consistência/timing; watchlist.
- Timing Engine (B.5) + estimação de λ.
- Grafo, clusters, independência, N_eff (B.6).
- Monitor de wallets qualificadas (WS/webhook + polling adaptativo) → `smart_wallet_events`.
- **Teste de persistência de skill** (G5) já reportado.
- Telas: Smart Wallet Ranking, Wallet Details.

**Aceite:** testes de PnL com transações reais conhecidas (fixtures de tx parseadas) batendo com cálculo manual; transferência não vira trade; wallet com 2 trades nunca no topo.

---

#### FASE 4 — Coin Engine, Match Engine e PAPER
**Entregas**
- Coin Engine completo (B.2) com vetos e reason codes.
- Match Engine (B.7) com estados, N_eff, executabilidade (cotação round-trip Jupiter sem `taker` = só quote).
- Registro de **todos** os candidatos e seus labels triple-barrier (calculados quando o horizonte fecha).
- Risk Engine (G12) completo.
- **Paper Trading** com preços reais e cotação Jupiter real, slippage/fees/rent estimados, latência simulada medida, registro independente (`mode='paper'`).
- Position monitor independente; TP/SL/trailing/time/emergency (B.10).
- Telas: Token Scanner, Match Engine (com razões), Open Positions, Trade History, Overview.

**Aceite:** paper rodando continuamente; cada decisão tem reasons; reinício do processo não perde posições paper.

---

#### FASE 5 — Quant Lab e Aprendizado
**Entregas**
- Feature store com `as_of`; dataset builder sem lookahead (teste automatizado que falha se feature usar dado > `t_decisão`).
- Treino walk-forward purgado + embargo; baselines; logística; HGB/RF condicionados a n; calibração; bootstrap de incerteza; ablação; permutation importance; drift (PSI); registry de modelos com aprovação manual.
- Backtesting por **replay de eventos** a partir de `dex_swaps`/`candidate_events` (mesmo código de decisão do online).
- Monte Carlo de drawdown e risco de ruína; Sharpe, Sortino, Deflated Sharpe, profit factor, expectancy com IC.
- Cálculo de `n` necessário e teste sequencial do edge.
- Tela Quant Lab.

**Aceite:** reprodutibilidade (mesmo seed/dados → mesmas métricas); teste de leakage passando; relatório de ablação respondendo "token+wallet melhora vs token-only?" com IC.

---

#### FASE 6 — Execução real (carteira dedicada, US$20)
**Entregas**
- Leitura de keypair de arquivo em `SECRETS_DIR` (formato JSON do Solana CLI), permissões restritas (Linux `chmod 600`; Windows ACL do usuário); opcional: arquivo cifrado com senha informada no boot (usa `cryptography`, somente se habilitado — decidir na fase).
- `SwapExecutor` real: `/order` com `taker` → validação da tx retornada (programas, signer, mints, valores) → assinatura → `/execute` (ou Router + RPC) → confirmação → leitura de balances pré/pós → `closeAccount` após venda total.
- **State machine** da ordem: `CREATED → QUOTED → SIGNED → SUBMITTED → CONFIRMED → SETTLED` | `FAILED` | `EXPIRED` | `UNKNOWN` (bloqueia o mint até reconciliar).
- Idempotency keys; regra de retry por `lastValidBlockHeight` (G13); reconciliação no boot e periódica.
- Proibições codificadas e testadas: nenhuma instrução de transferência para terceiros, nenhuma rota que não seja swap, nenhum mint de alavancagem/empréstimo; whitelist de programas permitidos na tx.
- Arming: `ENABLE_REAL_TRADING=true` + wallet configurada + saldo verificado + limites + frase + botão; desarma no restart.
- Testes de falha simulada (tx expirada, RPC fora, confirmação atrasada, saldo divergente, restart no meio de SUBMITTED).

**Go/No-Go para armar REAL (exibido no painel, não contornável sem editar config explícita):**
- Modelo `approved` com calibração OOS aceitável (ECE ≤ limite).
- Paper com ≥ N trades (N do cálculo de poder, mínimo sugerido 100) e **LCB 90% do EV líquido por trade > 0**.
- Zero divergências de reconciliação em paper nas últimas X horas.
- Primeiro período real com tamanho mínimo e limites diários reduzidos.

---

#### FASE 7 — Robustez e Linux
- Alertas externos opcionais; otimização de budget de API; supervisor de workers com restart; serviço systemd; testes em Ubuntu; guia de migração (copiar `DATA_DIR` via backup, `.env`, keypair); hardening; revisão de retenção; `PROJECT_STATUS.md` final.

### C.4 Testes obrigatórios (além da lista do `scanner.md`)
- Sem lookahead no dataset; purging/embargo correto.
- N_eff: 3 wallets idênticas ≈ 1; 3 independentes ≈ 3.
- Beta-Binomial e shrinkage: wallet 2/2 wins não supera 80/100.
- `p*` e EV com custos; Kelly ≤ 0 → veto; Kelly nunca > limite.
- TP líquido inclui rent/fees; arredondamento em unidades base do token (decimais).
- Token-2022 com transfer fee/freeze → veto.
- Retry só após expiração do blockhash; mesma tx reenviada mantém assinatura.
- Restart com ordem em `SUBMITTED` → reconcilia, não duplica.
- Kill switch e limites diários bloqueiam entradas mas **não** saídas.
- Máscara de segredos no logger.
- Nenhum teste usa a carteira real (fixture bloqueia se `ENABLE_REAL_TRADING` estiver ativo nos testes).

### C.5 O que depende de credenciais / pagamento (para o README)

| Integração | Precisa | Observação |
|---|---|---|
| DexScreener | nada | limites 60/300 rpm |
| Pump.fun API | **aprovação** + key | developers.pump.fun; 2 rps, 50k/dia |
| Bitquery | conta + token; streams/volume geralmente **pagos** | verificar plano/pontos |
| Solana RPC | RPC com WebSocket confiável (Helius/QuickNode/etc.) | público não serve para produção |
| Helius | API key (free tier limitado; planos pagos) | parsed tx, webhooks |
| Jupiter Swap V2 | key recomendada (Portal) | sem key: 0,5 rps |
| RugCheck | verificar quais endpoints exigem auth | complementar |
| GeckoTerminal | nada (limites baixos) | fallback de OHLCV |

### C.6 Riscos conhecidos e honestidade de expectativas
- É plausível que **não exista edge** líquido com US$2/US$0,05 após custos; o sistema foi desenhado para detectar isso e não operar.
- Memecoins têm risco de perda total por posição (rug/honeypot) que nenhum stop elimina.
- Dados de terceiros podem mudar/ficar indisponíveis; o sistema bloqueia entradas nesse caso.
- Latência de um PC doméstico no Windows é pior que a de bots profissionais co-localizados; estratégias de "bloco 0" estão fora de alcance e não devem ser tentadas.
- Nada aqui promete rentabilidade.

### C.7 Próximo passo imediato
1. Decidir se o repositório será movido para fora do OneDrive (recomendado).
2. Iniciar a FASE 1 e criar `PROJECT_STATUS.md`.
3. Em paralelo, o usuário solicita: chave Pump.fun (aprovação demora), conta Helius, key Jupiter, conta Bitquery.
