# Backup manual do SQLite (usa a API de backup online - seguro com WAL).
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location "$root\backend"
.\.venv\Scripts\python.exe -c "from app.services.backup import create_backup, verify_backup; p = create_backup(); print('backup:', p, '| integridade:', verify_backup(p))"
