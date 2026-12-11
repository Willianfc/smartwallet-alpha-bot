#!/usr/bin/env bash
# Instalacao completa (Linux): venv + deps Python + deps Node.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

echo "== Backend =="
cd "$ROOT/backend"
python3 -m venv .venv
./.venv/bin/python -m pip install --upgrade pip
./.venv/bin/python -m pip install -r requirements.txt

echo "== Frontend =="
cd "$ROOT/frontend"
npm install

echo ""
echo "Instalacao concluida."
echo "1) Copie .env.example para .env na raiz"
echo "2) Rode scripts/linux/start-backend.sh"
echo "3) Rode scripts/linux/start-frontend.sh"
