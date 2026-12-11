# Inicia o frontend (Vite dev server) em http://localhost:5173
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location "$root\frontend"
npm.cmd run dev
