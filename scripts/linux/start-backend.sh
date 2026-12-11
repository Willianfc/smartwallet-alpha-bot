#!/usr/bin/env bash
# Inicia o backend (FastAPI + workers) em http://127.0.0.1:8000
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT/backend"
exec ./.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
