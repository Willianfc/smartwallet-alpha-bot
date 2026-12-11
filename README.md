# SmartWallet Alpha Bot

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Ko-fi](https://img.shields.io/badge/Ko--fi-williandev-ff5f5f?logo=ko-fi)](https://ko-fi.com/williandev)

Quantitative platform for token analysis, smart-wallet tracking and trading on
Solana. It combines token quality, the quality/timing of the wallets that buy,
and mathematical expectation — and **only trades when there is proven
confluence**.

- Requirements: `scanner.md`
- Technical plan and mathematical decisions: `plano.md`
- Current development status: `PROJECT_STATUS.md`

> **Nothing here promises profitability.** The system was designed to discover
> whether a real statistical edge exists — including concluding that none does.

## Features

- Token discovery and market scanner (DexScreener)
- Smart-wallet tracking and scoring (wallet engine)
- Match engine: confluence between token quality and wallet behavior
- Paper-trading monitor with full audit trail
- Quant lab for backtesting and statistical validation
- Real-execution mode (gated, requires explicit arming every boot)
- Local dashboard with WebSocket live updates
- Solana RPC failover pool (Chainstack, Helius, GetBlock, Tatum, public)

## Stack

- **Backend:** Python, FastAPI, SQLAlchemy, SQLite (WAL), Alembic, NumPy/SciPy/scikit-learn
- **Frontend:** React 18, TypeScript, Vite, TailwindCSS, Recharts, Lucide
- **Infra:** PowerShell/bash scripts for install, run and backup

## Architecture (PHASE 1)

```
backend/   FastAPI + SQLAlchemy + SQLite(WAL) + Alembic   -> http://127.0.0.1:8000
frontend/  React + TypeScript + Vite + Tailwind           -> http://localhost:5173
scripts/   install and run (Windows PowerShell, Linux bash)
```

Data and secrets stay **outside the repository and synced folders**:

| Variable | Windows (default) | Linux (default) |
|---|---|---|
| `DATA_DIR` | `C:\swab-data` (via .env) | `~/.local/share/swab` |
| `SECRETS_DIR` | `C:\swab-secrets` (via .env) | `~/.swab-secrets` |

## Install (Windows)

```powershell
# At the project root:
powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1
```

## How to run

```powershell
# Terminal 1 - backend
scripts\windows\start-backend.ps1

# Terminal 2 - frontend
scripts\windows\start-frontend.ps1
```

Open http://localhost:5173. If `API_TOKEN` is empty in `.env`, the backend
prints an **ephemeral token in the boot log** — paste it in
Settings → Authentication (only needed for write actions).

## Configuration

Copy `.env.example` → `.env` and fill in what you need. The panel never shows
values, only "configured" (Settings → Secrets / Overview → Integrations).

| Variable | Where to get it | Cost |
|---|---|---|
| `API_TOKEN` | define any string (empty = ephemeral token per boot) | — |
| `PUMPFUN_API_KEY` | https://developers.pump.fun (requires approval) | free for approved; 2 req/s, 50k/day |
| `BITQUERY_TOKEN` | https://bitquery.io account | streams/volume usually paid |
| `HELIUS_API_KEY` | https://dashboard.helius.dev | limited free tier |
| `ALCHEMY_API_KEY` | https://dashboard.alchemy.com (Solana mainnet) | 30M CU/month free |
| `CHAINSTACK_TOKEN` | https://console.chainstack.com — node token (`mt_...`) | 3M req/month free |
| `GETBLOCK_URL` | create a Solana endpoint at https://getblock.io, paste full URL | free tier |
| `TATUM_API_KEY` | https://dashboard.tatum.io | 100k calls/month |
| `JUPITER_API_KEY` | https://portal.jup.ag | without key: 0.5 req/s |
| `SOLANA_KEYPAIR_PATH` | `solana-keygen new --outfile <file>` — dedicated wallet | — |

Free public integrations (no key): DexScreener, RugCheck, GeckoTerminal,
public Solana RPC (dev only).

## Real execution (US$20 experiment)

**Do not configure before PHASE 6 / Go-No-Go of `plano.md`.** When the time
comes:

1. Create a **dedicated wallet**: `solana-keygen new --outfile C:\swab-secrets\bot-wallet.json`
2. Send only the authorized capital (US$20 in SOL + fee reserve).
3. `.env`: `ENABLE_REAL_TRADING=true`, `SOLANA_KEYPAIR_PATH=C:\swab-secrets\bot-wallet.json`
4. Panel → Settings → `execution_mode = real` → type `ARMAR EXECUCAO REAL` → Arm.
5. It disarms automatically on every backend restart.

## Backup

```powershell
scripts\windows\backup.ps1    # online backup API - safe with WAL open
```

Backups go to `DATA_DIR\backups` with rotation of 7 and integrity checks.

## Migrating to Linux

1. `git clone` (or copy the repo, **without** `DATA_DIR`)
2. `bash scripts/linux/install.sh`
3. Copy `.env` and the latest backup from `DATA_DIR/backups`; restore as `swab.db`
4. `bash scripts/linux/start-backend.sh` and `start-frontend.sh`

## Tests

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest tests/ -q
cd frontend; npm.cmd run build   # includes tsc --noEmit
```

## Known limitations

- Active development; check `PROJECT_STATUS.md` for the current phase.
- Pump.fun requires manual approval of the API key.
- Free RPC endpoints are not reliable for production WebSocket ingestion.
- Dashboard binds to localhost; no multi-user support.

## ☕ Support this project

This project is open-source and free. If it helped you, consider supporting —
it helps keep development going and new bots coming.

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/williandev)

**Crypto donations**

| Coin | Address |
|------|---------|
| Solana (SOL) | `G72iZdL88jHPgU3N2nPACVea9vrXJnMPBEwFp7MKg1S3` |
| Ethereum (ETH) | `0x9B61b863a3B88feCb98F7530e6Caf7D620a35E6f` |
| Bitcoin (BTC) | `bc1qc7ds7jtypuc9tu09x8txvx5pfxaap8qtae7at7` |

**Contact:** willianfcamara.dev@gmail.com

---

# SmartWallet Alpha Bot 🇧🇷

Plataforma quantitativa de análise de tokens, smart wallets e trading na Solana.
Combina qualidade do token, qualidade/timing das wallets que compram e expectativa
matemática — e **só opera quando há confluência comprovada**.

- Requisitos: `scanner.md`
- Plano técnico e decisões matemáticas: `plano.md`
- Estado atual do desenvolvimento: `PROJECT_STATUS.md`

> **Nada aqui promete rentabilidade.** O sistema foi desenhado para descobrir
> se existe vantagem estatística real — inclusive para concluir que não existe.

## Features

- Descoberta de tokens e scanner de mercado (DexScreener)
- Rastreamento e pontuação de smart wallets (wallet engine)
- Match engine: confluência entre qualidade do token e comportamento das wallets
- Monitor de paper-trading com trilha de auditoria completa
- Laboratório quant para backtesting e validação estatística
- Modo de execução real (protegido, exige armamento explícito a cada boot)
- Dashboard local com atualizações via WebSocket
- Pool de failover de RPC Solana (Chainstack, Helius, GetBlock, Tatum, público)

## Stack

- **Backend:** Python, FastAPI, SQLAlchemy, SQLite (WAL), Alembic, NumPy/SciPy/scikit-learn
- **Frontend:** React 18, TypeScript, Vite, TailwindCSS, Recharts, Lucide
- **Infra:** scripts PowerShell/bash de instalação, execução e backup

## Arquitetura (FASE 1)

```
backend/   FastAPI + SQLAlchemy + SQLite(WAL) + Alembic   -> http://127.0.0.1:8000
frontend/  React + TypeScript + Vite + Tailwind           -> http://localhost:5173
scripts/   instalação e execução (Windows PowerShell, Linux bash)
```

Dados e segredos ficam **fora do repositório e de pastas sincronizadas**:

| Variável | Windows (padrão) | Linux (padrão) |
|---|---|---|
| `DATA_DIR` | `C:\swab-data` (via .env) | `~/.local/share/swab` |
| `SECRETS_DIR` | `C:\swab-secrets` (via .env) | `~/.swab-secrets` |

## Instalação (Windows)

```powershell
# Na raiz do projeto:
powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1
```

## Como rodar

```powershell
# Terminal 1 — backend
scripts\windows\start-backend.ps1

# Terminal 2 — frontend
scripts\windows\start-frontend.ps1
```

Abra http://localhost:5173. Se `API_TOKEN` estiver vazia no `.env`, o backend
imprime um **token efêmero no log de boot** — cole-o em Settings → Autenticação
(necessário só para ações de escrita).

## Configuração

Copie `.env.example` → `.env` e preencha o que precisar. O painel nunca exibe
valores, só "configurado" (Settings → Segredos / Overview → Integrações).

| Variável | Onde obter | Custo |
|---|---|---|
| `API_TOKEN` | defina qualquer string (vazio = token efêmero a cada boot) | — |
| `PUMPFUN_API_KEY` | https://developers.pump.fun (exige aprovação) | grátis p/ aprovados; 2 req/s, 50k/dia |
| `BITQUERY_TOKEN` | conta em https://bitquery.io | streams/volume geralmente pagos |
| `HELIUS_API_KEY` | https://dashboard.helius.dev | free tier limitado |
| `ALCHEMY_API_KEY` | https://dashboard.alchemy.com (Solana mainnet) | 30M CU/mês grátis |
| `CHAINSTACK_TOKEN` | https://console.chainstack.com — token do node (`mt_...`) | 3M req/mês grátis |
| `GETBLOCK_URL` | crie endpoint Solana em https://getblock.io e cole a URL completa | free tier |
| `TATUM_API_KEY` | https://dashboard.tatum.io | 100k chamadas/mês |
| `JUPITER_API_KEY` | https://portal.jup.ag | sem key: 0.5 req/s |
| `SOLANA_KEYPAIR_PATH` | `solana-keygen new --outfile <arquivo>` — carteira dedicada | — |

Integrações públicas gratuitas (sem key): DexScreener, RugCheck, GeckoTerminal,
RPC público Solana (só para dev).

## Execução real (experimento de US$20)

**Não configure antes da FASE 6 / Go-No-Go do `plano.md`.** Quando chegar a hora:

1. Crie uma **carteira dedicada**: `solana-keygen new --outfile C:\swab-secrets\bot-wallet.json`
2. Envie só o capital autorizado (US$20 em SOL + reserva de fees).
3. `.env`: `ENABLE_REAL_TRADING=true`, `SOLANA_KEYPAIR_PATH=C:\swab-secrets\bot-wallet.json`
4. Painel → Settings → `execution_mode = real` → digitar `ARMAR EXECUCAO REAL` → Armar.
5. Desarma automaticamente a cada reinício do backend.

## Backup

```powershell
scripts\windows\backup.ps1    # API de backup online — seguro com WAL aberto
```

Backups em `DATA_DIR\backups` com rotação de 7 e verificação de integridade.

## Migração para Linux

1. `git clone` (ou copie o repo, **sem** `DATA_DIR`)
2. `bash scripts/linux/install.sh`
3. Copie `.env` e o último backup de `DATA_DIR/backups`; restaure como `swab.db`
4. `bash scripts/linux/start-backend.sh` e `start-frontend.sh`

## Testes

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest tests/ -q
cd frontend; npm.cmd run build   # inclui tsc --noEmit
```

## Limitações conhecidas

- Desenvolvimento ativo; veja a fase atual em `PROJECT_STATUS.md`.
- Pump.fun exige aprovação manual da API key.
- Endpoints RPC gratuitos não são confiáveis para ingestão WebSocket em produção.
- O dashboard roda em localhost; sem suporte multiusuário.

## ☕ Apoie o projeto

Este projeto é open-source e gratuito. Se ele te ajudou, considere apoiar —
ajuda a manter o desenvolvimento e novos bots chegando.

[![Ko-fi](https://ko-fi.com/img/githubbutton_sm.svg)](https://ko-fi.com/williandev)

**Doações em cripto**

| Moeda | Endereço |
|-------|----------|
| Solana (SOL) | `G72iZdL88jHPgU3N2nPACVea9vrXJnMPBEwFp7MKg1S3` |
| Ethereum (ETH) | `0x9B61b863a3B88feCb98F7530e6Caf7D620a35E6f` |
| Bitcoin (BTC) | `bc1qc7ds7jtypuc9tu09x8txvx5pfxaap8qtae7at7` |

**Contato:** willianfcamara.dev@gmail.com
