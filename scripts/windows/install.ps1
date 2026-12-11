# Instalacao completa (Windows): venv + deps Python + deps Node.
# Uso: powershell -ExecutionPolicy Bypass -File scripts\windows\install.ps1
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$root = (Resolve-Path "$PSScriptRoot\..\..").Path

Write-Host "== Backend ==" -ForegroundColor Cyan
Set-Location "$root\backend"
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

Write-Host "== Frontend ==" -ForegroundColor Cyan
Set-Location "$root\frontend"
npm.cmd install

Write-Host ""
Write-Host "Instalacao concluida." -ForegroundColor Green
Write-Host "1) Copie .env.example para .env na raiz (se ainda nao existir)"
Write-Host "2) Rode scripts\windows\start-backend.ps1"
Write-Host "3) Rode scripts\windows\start-frontend.ps1"
