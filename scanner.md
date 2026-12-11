# PROJETO: SMARTWALLET ALPHA BOT
## Plataforma quantitativa de análise de tokens, smart wallets e trading automatizado na Solana

Você será o arquiteto de software, engenheiro Python, engenheiro React, engenheiro de dados e quant researcher responsável por desenvolver este projeto completo.

Não quero apenas uma demonstração visual ou um protótipo com funcionalidades simuladas. Quero uma aplicação funcional, modular, preparada para operar com dados reais e, mediante autorização explícita, executar compras e vendas reais na blockchain Solana.

Você deve tomar decisões técnicas e matemáticas por conta própria. Não espere que eu indique fórmulas, indicadores ou algoritmos. Pesquise e implemente as melhores abordagens matemáticas adequadas a cada problema.

Não invente dados, resultados, APIs ou funcionalidades. Se uma integração depender de chave, aprovação ou assinatura, implemente o adaptador e informe exatamente o que falta para ativá-la.

---

# 1. OBJETIVO PRINCIPAL

Desenvolver um bot quantitativo que identifique oportunidades de trading em tokens da Solana combinando duas análises independentes:

A) ANÁLISE DA MOEDA:
- Liquidez.
- Volume.
- Momentum.
- Compradores e vendedores.
- Concentração de holders.
- Idade do token.
- Market cap.
- Volatilidade.
- Comportamento das transações.
- Segurança do token.
- Histórico de preços.
- Atividade on-chain.

B) ANÁLISE DOS TRADERS:
- Descobrir wallets lucrativas.
- Calcular PnL realizado e não realizado.
- Calcular ROI.
- Calcular win rate.
- Medir consistência.
- Identificar traders com bom timing.
- Identificar wallets que compram antes de movimentos relevantes.
- Avaliar drawdown.
- Identificar estratégias recorrentes.
- Descobrir quais tokens os melhores traders estão comprando.

C) MATCH ENGINE:

Combinar a qualidade da moeda com a qualidade do trader.

A regra central:

Uma moeda pode apresentar excelentes indicadores, mas se não houver confirmação de wallets qualificadas, não deve ser comprada.

Uma wallet pode ser excelente, mas se comprar uma moeda com liquidez ruim, risco elevado ou indicadores negativos, também não devemos entrar.

A compra deve acontecer somente quando houver confluência entre:

- Qualidade do token.
- Qualidade das wallets.
- Timing das entradas.
- Liquidez.
- Segurança.
- Expectativa matemática positiva.

O objetivo é descobrir se essa combinação produz vantagem estatística real.

---

# 2. TECNOLOGIAS OBRIGATÓRIAS

Backend:
- Python 3.12 ou superior.
- FastAPI.
- SQLAlchemy.
- SQLite.
- Pydantic.
- asyncio.
- httpx.
- WebSockets.
- Pytest.

Frontend:
- React.
- TypeScript.
- Vite.
- Tailwind CSS.
- Lucide React.
- Recharts.

Não adicionar bibliotecas desnecessárias.

Banco de dados:
- SQLite com WAL habilitado.
- Foreign keys.
- Índices adequados.
- Migrations com Alembic.
- Transações consistentes.
- Backup automático.

A aplicação deve funcionar inicialmente em Windows 10/11 e depois ser transferida para Ubuntu Linux sem alterações estruturais.

Utilizar caminhos relativos, pathlib, variáveis de ambiente e configurações independentes do sistema operacional.

Criar também:
- requirements.txt.
- .env.example.
- .gitignore.
- README.md.
- Scripts de inicialização Windows.
- Scripts de inicialização Linux.
- Dockerfile.
- docker-compose.yml.
- Testes automatizados.

---

# 3. FONTES DE DADOS

Implementar integrações independentes e adaptáveis.

## 3.1 DexScreener

Documentação:
https://docs.dexscreener.com/api/reference

Utilizar para:
- Descobrir tokens e pares.
- Obter preços.
- Obter liquidez.
- Obter volume.
- Obter transações.
- Obter market cap/FDV quando disponível.
- Obter variação de preço em diferentes períodos.
- Identificar pares recentes.
- Acompanhar pools.

Criar mecanismos de cache e respeito aos limites de requisições.

Não considerar os dados do DexScreener como confirmação de uma operação executada.

## 3.2 Pump.fun

Documentação:
https://docs.pump.fun/

Utilizar a API oficial quando houver autorização e chave disponível.

Buscar:
- Leaderboards de PnL.
- Rankings de traders.
- Trades de wallets.
- Posições.
- Portfólios.
- Informações públicas de usuários.
- Tokens negociados.
- Histórico de atividade.

A API oficial é somente leitura. Não utilizar Pump.fun como camada de execução.

Implementar também suporte a dados de tokens recém-lançados e bonding curves, utilizando fontes documentadas e compatíveis.

Não assumir que todas as rotas estarão disponíveis sem aprovação e permissões.

## 3.3 Bitquery

Documentação:
https://docs.bitquery.io/

Criar integração para:
- Trades on-chain.
- Compras e vendas.
- Histórico de transações.
- Atividade por wallet.
- Dados de holders.
- Concentração de tokens.
- Dados históricos.
- Eventos em tempo real.
- Identificação de padrões de compra.
- Atividade de Pump.fun e DEXs.

Priorizar streams quando forem economicamente viáveis.

A integração deve suportar indisponibilidade, paginação, reconexão e limites de utilização.

## 3.4 Solana RPC

Utilizar RPC para:
- Consultar saldos.
- Consultar transações.
- Verificar assinaturas.
- Consultar estado de transações.
- Identificar contas e mint addresses.
- Confirmar operações.
- Consultar informações necessárias à execução.

Permitir configuração de RPC próprio ou provedor externo.

## 3.5 Segurança adicional

Criar adaptadores para provedores de análise de risco, como:
- RugCheck.
- Helius.
- Outras fontes documentadas de segurança e inteligência on-chain.

Essas fontes devem complementar, não substituir, nossas próprias verificações.

---

# 4. TOKEN SCANNER

Criar um scanner que descubra oportunidades continuamente.

Monitorar:
- Tokens novos.
- Tokens em bonding curve.
- Tokens que migraram para DEX.
- Tokens com crescimento de volume.
- Tokens com aumento de compradores.
- Tokens com atividade de wallets qualificadas.

Criar diferentes ciclos de processamento:

1. Descoberta geral: a cada 60 segundos, ajustável.
2. Atualização de mercado: a cada 10 a 30 segundos para tokens prioritários, respeitando limites das APIs.
3. Monitoramento de wallets qualificadas: orientado a eventos e polling adaptativo.
4. Monitoramento de posições abertas: tão frequente quanto a infraestrutura permitir, sem depender do ciclo de descoberta.

Criar uma fila de prioridade.

Cada token deve possuir:
- Mint address.
- Nome.
- Símbolo.
- Preço.
- Liquidez.
- Volume.
- Market cap.
- Idade.
- Número de compradores.
- Número de vendedores.
- Histórico de preço.
- Origem.
- Pool principal.
- Última atualização.

Nunca utilizar somente o símbolo do token como identificador. O mint address é a identidade principal.

---

# 5. ANÁLISE QUANTITATIVA DAS MOEDAS

Criar um Coin Analysis Engine.

Implementar, avaliar e combinar:

## Indicadores de mercado
- RSI.
- EMA.
- SMA.
- VWAP quando os dados permitirem.
- ATR.
- Bollinger Bands.
- Retornos em múltiplas janelas.
- Momentum.
- Volatilidade realizada.
- Volume relativo.
- Volume acceleration.
- Buy/Sell ratio.
- Trade size distribution.
- Número de compradores únicos.
- Liquidez/market cap.
- Volume/liquidez.

## Microestrutura
- Spread estimado.
- Slippage estimado.
- Profundidade disponível.
- Impacto de mercado.
- Distribuição de tamanho das ordens.
- Compras e vendas consecutivas.
- Concentração do fluxo de ordens.
- Sinais de wash trading.

## Segurança
- Concentração de holders.
- Concentração do deployer.
- Relação entre wallets.
- Liquidez disponível.
- Liquidez bloqueada, quando verificável.
- Autoridades e permissões do token.
- Possibilidade de venda.
- Histórico do deployer.
- Distribuição de supply.
- Padrões de sniping.
- Sinais de rug pull.

Não confiar cegamente em qualquer indicador individual.

Criar um Coin Score de 0 a 100, com pesos configuráveis.

Os pesos iniciais devem ser hipóteses, não verdades matemáticas.

---

# 6. SMART WALLET ENGINE

Esta é uma das partes mais importantes do projeto.

Criar um mecanismo para descobrir e classificar traders.

Fontes:
- Leaderboards Pump.fun.
- Bitquery.
- Dados on-chain.
- Wallets descobertas pelos próprios scanners.
- Wallets adicionadas manualmente.

Cada wallet deverá possuir um perfil histórico.

Calcular:

- PnL realizado.
- PnL não realizado.
- ROI.
- Win rate.
- Quantidade de operações.
- Lucro médio.
- Perda média.
- Profit factor.
- Expectancy.
- Maximum drawdown.
- Consistência.
- Performance de 7 dias.
- Performance de 30 dias.
- Performance de 90 dias.
- Tempo médio de permanência.
- Timing das entradas.
- Performance por categoria de token.
- Performance por faixa de market cap.
- Performance por liquidez.
- Performance em tokens recém-lançados.

IMPORTANTE:

Não confundir transferências entre carteiras com compras ou vendas.

Não considerar transferências como lucro.

Reconstruir posições utilizando swaps e transações efetivas sempre que possível.

Considerar custos e taxas quando os dados permitirem.

Quando não for possível calcular uma métrica corretamente, marcá-la como desconhecida, não inventar valores.

## Trader Score

Criar uma pontuação de 0 a 100.

Considerar:
- ROI.
- PnL realizado.
- Win rate.
- Expectancy.
- Consistência.
- Drawdown.
- Quantidade de operações.
- Performance recente.
- Qualidade do timing.
- Performance por categoria.

Utilizar suavização bayesiana para evitar que wallets com poucas operações ocupem posições exageradamente altas.

Utilizar métodos de shrinkage para reduzir resultados extremos com baixa amostra.

Não permitir que um único trade excepcional determine todo o ranking.

Criar rankings:
- Geral.
- 7 dias.
- 30 dias.
- 90 dias.
- Por categoria de token.
- Por market cap.
- Por estratégia.
- Por consistência.
- Por timing.

Criar uma lista de observação de wallets.

---

# 7. WALLET INTELLIGENCE E DETECÇÃO DE GRUPOS

Criar um sistema de relacionamento entre wallets.

Identificar:
- Wallets que frequentemente compram juntas.
- Wallets que negociam os mesmos tokens.
- Compras coordenadas.
- Possíveis clusters.
- Relações recorrentes entre carteiras.
- Padrões de distribuição de tokens.
- Possíveis insiders.
- Wallets que compram antes de outras.
- Wallets que parecem copiar outros traders.

Não afirmar que duas wallets pertencem à mesma pessoa sem evidência.

Calcular uma pontuação de independência entre traders.

Evitar contar várias wallets relacionadas como confirmações independentes.

Criar um Smart Wallet Graph para representar relacionamentos.

---

# 8. SMART WALLET TIMING ENGINE

Não basta descobrir que uma wallet comprou.

Precisamos descobrir quando comprou.

Registrar:
- Horário da compra.
- Preço da compra.
- Preço antes da compra.
- Preço depois de 1, 3, 5, 10, 15, 30 e 60 minutos.
- Retorno após a entrada.
- Drawdown posterior.
- Tempo até o movimento.
- Tempo até o pico.
- Tempo até o stop hipotético.

Calcular a qualidade histórica do timing de cada trader.

Implementar decaimento temporal:

W(t) = exp(-lambda * t)

O parâmetro lambda deve poder ser estimado a partir do comportamento histórico de cada trader, com regularização para evitar overfitting.

Uma compra antiga deve perder relevância.

Priorizar compras recentes.

---

# 9. MATCH ENGINE

Este é o cérebro principal.

Combinar:

- Coin Score.
- Trader Score.
- Trader Timing.
- Independência das wallets.
- Número de traders qualificados.
- Concentração das compras.
- Momentum.
- Volume.
- Liquidez.
- Segurança.
- Custos de execução.

Exemplo:

Token A:
Coin Score: 88.

Wallet 1:
Trader Score: 94.
Compra recente.

Wallet 2:
Trader Score: 91.
Compra recente.

Wallet 3:
Trader Score: 87.
Compra recente.

O sistema identifica uma confluência.

Token B:
Coin Score: 95.
Nenhuma wallet qualificada comprou.

Resultado: não comprar.

Token C:
Coin Score: 75.
Wallet excelente comprou.

Resultado: não comprar se a qualidade do token for insuficiente.

Criar Signal Score de 0 a 100.

Criar thresholds configuráveis.

O sistema deve distinguir:
- Oportunidade.
- Watchlist.
- Match confirmado.
- Entrada autorizada.
- Entrada rejeitada.

Não utilizar apenas uma soma arbitrária de scores.

Criar modelos que avaliem se a combinação entre moeda e wallet realmente melhora a probabilidade de retorno.

Medir a contribuição incremental de cada fonte de informação.

---

# 10. QUANT ENGINE: MATEMÁTICA E ESTATÍSTICA

Não quero um algoritmo baseado somente em indicadores técnicos.

Criar um módulo quantitativo independente.

Implementar e avaliar as seguintes abordagens quando forem adequadas:

## Probabilidade
- Bayesian inference.
- Beta-Binomial para estimativas de win rate.
- Logistic Regression.
- Gradient Boosting.
- Random Forest como modelo de comparação.
- Model calibration.
- Ensemble learning.

## Estatística
- Expectancy.
- Conditional probability.
- Bayesian updating.
- Confidence intervals.
- Bootstrap.
- Monte Carlo.
- Hypothesis testing.
- Statistical significance.
- Correlation analysis.
- Feature importance.
- Ablation testing.

## Estratégia
- Expected Value.
- Risk/Reward.
- Fractional Kelly.
- Drawdown constraints.
- Volatility targeting.
- Position sizing.
- Adaptive take profit.
- Adaptive stop loss.
- Regime detection.

## Objetivo principal

Estimar:

P(TP antes de SL | Token, Wallet, Timing, Mercado)

Estimar também:
- Probabilidade de TP.
- Probabilidade de SL.
- Probabilidade de não atingir nenhum dos dois no horizonte definido.
- Retorno esperado.
- Perda esperada.
- Tempo esperado de permanência.
- Risco de cauda.

Calcular:

EV = P(win) * ganho_liquido - P(loss) * perda_liquida

Só autorizar operações com expectativa positiva, custos incluídos e margem de segurança estatística.

Não tratar probabilidades previstas pelo modelo como probabilidades verdadeiras.

Calibrar os modelos e apresentar intervalos de incerteza.

---

# 11. MODELO DE APRENDIZADO

O sistema deve melhorar utilizando resultados observados.

Criar:
- Feature Store.
- Histórico de features.
- Histórico de sinais.
- Histórico de operações.
- Resultado posterior dos tokens.
- Resultado das wallets.
- Resultado dos matches.
- Comparação entre previsão e realidade.

Treinar modelos periodicamente.

Utilizar:
- Walk-forward validation.
- Out-of-sample testing.
- Purged temporal validation quando aplicável.
- Prevenção de data leakage.
- Comparação com baseline.
- Detecção de overfitting.
- Monitoramento de concept drift.

Não treinar e avaliar utilizando os mesmos dados.

Não permitir que o modelo utilize informações futuras.

Não alterar automaticamente a estratégia de produção sem validação e aprovação.

Criar versões dos modelos e registrar qual versão tomou cada decisão.

---

# 12. EXECUÇÃO REAL NA SOLANA

Utilizar Jupiter Swap API V2:

https://developers.jup.ag/docs/swap

Implementar:
- Cotação.
- Verificação de rota.
- Verificação de liquidez.
- Slippage configurável.
- Priority fees.
- Assinatura de transação.
- Envio.
- Confirmação.
- Reconciliação.
- Venda.
- Consulta de saldo.
- Registro de assinatura on-chain.

Utilizar uma carteira dedicada exclusivamente ao experimento.

A chave privada deve permanecer exclusivamente no backend.

Nunca enviar chave privada ao React.

Preferir integração com arquivo de segredo protegido ou secret manager.

Não registrar chaves em logs.

Não permitir saques automáticos.

Não permitir transferência automática de fundos para outros endereços.

Não utilizar alavancagem.

Não utilizar empréstimos.

Não utilizar posições short.

Apenas swaps spot.

## Segurança da execução

Criar:
- Idempotency keys.
- Controle de transações duplicadas.
- Transaction state machine.
- Retry seguro.
- Reconciliação após reinicialização.
- Verificação de assinatura.
- Confirmação de recebimento dos tokens.
- Confirmação de venda.
- Controle de saldo reservado.

Nunca considerar uma cotação como uma compra executada.

Nunca considerar uma solicitação de venda como uma venda concluída.

Se a transação ficar pendente, o sistema deverá verificar sua situação antes de tentar novamente.

Se não for possível confirmar o estado da posição, bloquear novas entradas naquela posição.

---

# 13. GERENCIAMENTO DO CAPITAL

Configuração inicial:

Capital autorizado: US$20.

Tamanho inicial da posição: US$2.

Máximo de posições simultâneas: 2.

Take profit desejado: US$0,05 líquido por operação.

Stop loss: calculado e configurável.

Alavancagem: zero.

Reinvestimento automático: desativado inicialmente.

Não ultrapassar os limites configurados.

Manter reserva para taxas e operações.

Não utilizar todo o saldo em posições.

Se o custo de entrada e saída tornar o lucro líquido esperado inviável, rejeitar a operação.

## Position Sizing

Implementar:
- Fixed fractional.
- Fractional Kelly.
- Risk-based sizing.
- Liquidity-based sizing.

Kelly nunca poderá ultrapassar os limites de risco definidos pelo administrador.

Com capital de US$20, manter a posição limitada a US$2 na configuração inicial.

Não fazer martingale.

Não aumentar posições perdedoras.

Não fazer averaging down automático.

Não aumentar o capital automaticamente.

---

# 14. TAKE PROFIT E STOP LOSS

O sistema deve calcular preços de saída considerando:

- Preço de entrada efetivo.
- Quantidade recebida.
- Taxa de entrada.
- Taxa de saída estimada.
- Gas.
- Priority fees.
- Slippage.
- Impacto de mercado.
- Valor efetivamente recuperável.

O objetivo é alcançar US$0,05 de lucro líquido, não apenas uma valorização nominal de 2,5%.

Implementar:
- Take profit fixo.
- Stop loss.
- Trailing stop opcional.
- Time stop.
- Liquidity emergency exit.
- Risk-based exit.

Criar mecanismos para evitar vender quando a operação não é executável nas condições previstas.

O sistema deverá continuar monitorando posições abertas mesmo que o scanner geral esteja pausado.

A proteção não deve depender somente do frontend.

---

# 15. PAPER TRADING E REAL TRADING

Implementar dois modos independentes:

PAPER:
- Operações simuladas.
- Preços reais.
- Slippage estimado.
- Custos estimados.
- Registro independente.

REAL:
- Transações reais.
- Carteira Solana.
- Execução via Jupiter.
- Confirmação on-chain.

O modo REAL deve exigir:
1. Configuração da carteira.
2. Verificação de saldo.
3. Configuração de limites.
4. Confirmação explícita no painel.
5. Variável de ambiente ENABLE_REAL_TRADING=true.
6. Botão de ARMAR EXECUÇÃO REAL.

O modo REAL deve iniciar desarmado após cada reinicialização, exigindo nova autorização.

Não colocar o sistema em produção real automaticamente.

---

# 16. DASHBOARD REACT

Criar uma interface profissional de trading, com visual moderno, limpo e sem aparência genérica de aplicação gerada por IA.

Não usar excesso de cards, gradientes ou elementos decorativos.

Utilizar uma hierarquia visual clara, tabelas funcionais e gráficos úteis.

## Tela 1: Overview

Mostrar:
- Capital.
- Saldo disponível.
- Capital investido.
- PnL realizado.
- PnL não realizado.
- PnL total.
- Win rate.
- Profit factor.
- Drawdown.
- Trades executados.
- Posições abertas.
- Estado do bot.
- Estado das integrações.

## Tela 2: Token Scanner

Tabela com:
- Token.
- Símbolo.
- Preço.
- Market cap.
- Liquidez.
- Volume.
- Variação.
- Coin Score.
- Quantidade de smart wallets comprando.
- Match Score.
- Risco.
- Status.

Filtros e ordenação.

## Tela 3: Smart Wallet Ranking

Tabela com:
- Rank.
- Wallet.
- Trader Score.
- PnL.
- ROI.
- Win rate.
- Profit factor.
- Drawdown.
- Operações.
- Performance recente.
- Timing Score.

Permitir abrir detalhes de cada wallet.

## Tela 4: Wallet Details

Mostrar:
- Histórico de trades.
- Tokens negociados.
- Posições.
- Entradas.
- Saídas.
- ROI.
- PnL.
- Performance por período.
- Gráfico de evolução.
- Tempo médio de retenção.
- Tokens nos quais teve melhor desempenho.
- Tokens nos quais teve pior desempenho.

## Tela 5: Match Engine

Mostrar oportunidades em tempo real.

Exemplo:

TOKEN ABC

Coin Score: 88.

Trader Score médio: 93.

Smart wallets qualificadas: 3.

Compras recentes: 3.

Timing Score: 96.

Liquidez: adequada.

Probabilidade estimada de TP: 74%.

EV líquido: positivo.

Signal Score: 91.

Status: oportunidade aprovada ou rejeitada.

Exibir sempre as razões da decisão.

## Tela 6: Open Positions

Mostrar:
- Token.
- Quantidade.
- Custo de entrada.
- Preço atual.
- Valor de saída estimado.
- PnL bruto.
- PnL líquido estimado.
- Take profit.
- Stop loss.
- Tempo aberto.
- Estado da transação.

Permitir fechar manualmente uma posição.

## Tela 7: Trade History

Histórico completo:
- Compras.
- Vendas.
- Assinaturas.
- Preços.
- Quantidades.
- Custos.
- Lucros.
- Perdas.
- Motivos de entrada.
- Motivos de saída.
- Wallets que confirmaram a entrada.
- Modelo utilizado.

## Tela 8: Quant Lab

Mostrar:
- EV.
- Win rate.
- Profit factor.
- Sharpe.
- Sortino.
- Maximum drawdown.
- Expectancy.
- Distribuição dos retornos.
- Calibração das probabilidades.
- Comparação entre modelos.
- Backtests.
- Walk-forward.
- Resultados por estratégia.

## Tela 9: Settings

Permitir configurar:
- APIs.
- RPC.
- Capital máximo.
- Tamanho de posição.
- Posições simultâneas.
- Take profit.
- Stop loss.
- Score mínimo.
- Trader Score mínimo.
- Liquidez mínima.
- Limites de slippage.
- Frequência de scanner.
- Modo de execução.

Nunca mostrar chaves privadas ou segredos.

## Tela 10: Logs e Alertas

Mostrar:
- Erros.
- APIs indisponíveis.
- Wallets detectadas.
- Matches.
- Operações.
- Transações pendentes.
- Falhas de execução.
- Alertas de segurança.

---

# 17. BANCO DE DADOS SQLITE

Criar estrutura normalizada com as seguintes entidades:

- tokens
- token_pairs
- token_snapshots
- token_candles
- token_features
- wallets
- wallet_snapshots
- wallet_trades
- wallet_positions
- wallet_rankings
- wallet_relationships
- wallet_clusters
- smart_wallet_events
- matches
- signals
- model_predictions
- model_versions
- strategies
- backtest_runs
- orders
- transactions
- positions
- trades
- portfolio_snapshots
- risk_events
- api_events
- system_logs
- settings

Armazenar timestamps em UTC.

Utilizar índices adequados para consultas históricas.

Criar retenção configurável para snapshots de alta frequência, preservando dados necessários à auditoria e ao treinamento.

Evitar duplicidade de eventos.

---

# 18. ARQUITETURA DO BACKEND

Organizar o código em módulos.

Sugestão:

backend/
  app/
    main.py
    config.py
    database.py
    api/
    core/
    models/
    schemas/
    repositories/
    services/
    integrations/
      dexscreener/
      pumpfun/
      bitquery/
      solana/
      jupiter/
      rugcheck/
    scanner/
    wallet_engine/
    coin_engine/
    match_engine/
    quant_engine/
    risk_engine/
    execution/
    portfolio/
    learning/
    backtesting/
    monitoring/
    workers/
  migrations/
  tests/
  requirements.txt

Separar completamente:
- Aquisição de dados.
- Normalização.
- Análise.
- Previsão.
- Decisão.
- Execução.
- Reconciliação.

Utilizar interfaces/adapters para fontes externas.

Não espalhar chamadas de APIs dentro das regras matemáticas.

Criar um sistema centralizado de logs.

---

# 19. TESTES E VALIDAÇÃO

Criar testes para:

- Cálculo de PnL.
- ROI.
- Win rate.
- Profit factor.
- Expectancy.
- Kelly.
- Bayesian updating.
- Coin Score.
- Trader Score.
- Match Score.
- Decaimento temporal.
- Position sizing.
- Take profit.
- Stop loss.
- Slippage.
- Taxas.
- Reconciliação.
- Detecção de duplicidade.
- Recuperação após reinicialização.

Criar testes com dados reais históricos quando disponíveis.

Criar testes de integração com APIs em modo somente leitura.

Criar testes de execução usando ambiente controlado e simulações de falha.

Nenhum teste deve utilizar a carteira real sem autorização explícita.

---

# 20. REGRAS DE INTELIGÊNCIA DO PROJETO

Estas regras são obrigatórias:

1. Não comprar somente porque o preço está subindo.
2. Não comprar somente porque uma wallet famosa comprou.
3. Não confiar somente no PnL de uma wallet.
4. Não confundir transferências com operações.
5. Não contar wallets correlacionadas como confirmações independentes.
6. Não usar volume como sinônimo de demanda real.
7. Não entrar sem avaliar liquidez e possibilidade de saída.
8. Não executar se o EV líquido for negativo.
9. Não permitir que Kelly ultrapasse o limite de capital.
10. Não utilizar dados futuros nos modelos.
11. Não permitir que o modelo se autoavalie com os próprios dados de treinamento.
12. Registrar oportunidades rejeitadas.
13. Registrar todos os custos.
14. Não inventar probabilidades.
15. Não inventar PnL.
16. Não prometer rentabilidade.
17. Se não houver oportunidade, não operar.
18. Se houver falha de dados críticos, bloquear novas entradas.
19. Se a posição não puder ser reconciliada, bloquear novas operações relacionadas.
20. Preservar sempre o capital autorizado.

---

# 21. DESENVOLVIMENTO EM ETAPAS

Não tentar construir tudo em um único arquivo.

Desenvolver por etapas, mantendo o sistema executável.

FASE 1:
- Estrutura do projeto.
- FastAPI.
- SQLite.
- React.
- Dashboard inicial.
- Configurações.
- Logs.
- Health checks.

FASE 2:
- DexScreener.
- Pump.fun.
- Bitquery.
- Solana RPC.
- Scanner.
- Persistência dos dados.

FASE 3:
- Wallet Engine.
- Histórico de trades.
- Ranking.
- Trader Score.
- Wallet Timing.
- Relacionamentos.

FASE 4:
- Coin Analysis.
- Coin Score.
- Match Engine.
- Signal Score.
- Quant Engine.

FASE 5:
- Backtesting.
- Walk-forward.
- Calibração.
- Monte Carlo.
- Quant Lab.

FASE 6:
- Jupiter.
- Carteira dedicada.
- Execução.
- Reconciliação.
- TP/SL.
- Gestão dos US$20.

FASE 7:
- Aprimoramento.
- Alertas.
- Otimização.
- Recuperação de falhas.
- Preparação Linux.

---

# 22. REQUISITOS DE ENTREGA

Quero o projeto funcionando, não apenas arquivos de exemplo.

Ao concluir:

1. Entregar todos os arquivos.
2. Explicar como instalar no Windows.
3. Criar um script para instalar dependências.
4. Criar um script para iniciar backend e frontend.
5. Criar .env.example.
6. Explicar como configurar cada API.
7. Explicar quais APIs exigem aprovação ou pagamento.
8. Explicar como criar uma carteira dedicada.
9. Explicar como configurar os US$20.
10. Explicar como ativar o trading real.
11. Criar instruções de backup do SQLite.
12. Criar instruções para migrar para Linux.
13. Executar os testes.
14. Corrigir erros encontrados.
15. Apresentar as funcionalidades efetivamente implementadas e as que ainda dependem de credenciais.

Criar também um README com arquitetura, fluxos, endpoints, tabelas e decisões matemáticas.

Não utilizar dados falsos para preencher o dashboard. Quando não houver dados, mostrar claramente que a integração ainda não foi configurada ou que não há dados disponíveis.

---

# 23. AUTONOMIA DO AGENTE DE DESENVOLVIMENTO

Você tem autonomia para decidir:
- Fórmulas.
- Indicadores.
- Modelos estatísticos.
- Estrutura de banco.
- Arquitetura.
- Estratégias de otimização.
- Métodos de detecção de anomalias.
- Técnicas de aprendizado.

Mas deve documentar suas escolhas e justificá-las matematicamente.

Quando existirem alternativas, comparar as opções e escolher a mais apropriada.

Não simplificar a matemática apenas para terminar mais rápido.

Não substituir funcionalidades complexas por placeholders silenciosos.

Se uma funcionalidade depender de uma API indisponível, desenvolver a interface de integração e informar a limitação.

Trabalhar continuamente por etapas, testar o código e corrigir problemas antes de avançar.

Se o contexto da sessão acabar, manter um arquivo PROJECT_STATUS.md com:
- O que foi concluído.
- O que está funcionando.
- O que está pendente.
- Erros conhecidos.
- Próximas tarefas.

O objetivo final é construir um laboratório quantitativo de trading on-chain que identifique oportunidades combinando qualidade de tokens, inteligência de wallets, timing e expectativa matemática positiva, com execução real controlada na Solana.

**PRINCÍPIO FUNDAMENTAL: NÃO QUEREMOS OPERAR MUITO. QUEREMOS OPERAR SOMENTE QUANDO OS DADOS INDICAREM UMA VANTAGEM ESTATÍSTICA REAL.**

Comece pela FASE 1, crie a estrutura completa e avance pelas demais fases sem abandonar o projeto em uma simples demonstração visual.
