#!/usr/bin/env bash
# Backup manual do SQLite (API de backup online - seguro com WAL).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT/backend"
./.venv/bin/python -c "from app.services.backup import create_backup, verify_backup; p = create_backup(); print('backup:', p, '| integridade:', verify_backup(p))"
