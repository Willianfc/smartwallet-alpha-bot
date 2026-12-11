# Watchdog: sobe o backend e o reinicia se o processo morrer ou a API travar
# (3 falhas seguidas de /api/health). Uso: powershell -File scripts\windows\run-forever.ps1
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
Set-Location "$root\backend"
$py = ".\.venv\Scripts\python.exe"
$logDir = "C:\swab-data"
while ($true) {
    $p = Start-Process -FilePath $py -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000" `
        -PassThru -WindowStyle Hidden `
        -RedirectStandardOutput "$logDir\backend.out.log" -RedirectStandardError "$logDir\backend.err.log"
    Start-Sleep -Seconds 180   # boot (migracoes) pode demorar
    $fails = 0
    while (-not $p.HasExited) {
        try { Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 30 | Out-Null; $fails = 0 }
        catch { $fails++ }
        if ($fails -ge 3) { taskkill /PID $($p.Id) /T /F | Out-Null; break }
        Start-Sleep -Seconds 60
    }
    Add-Content "$logDir\watchdog.log" "$(Get-Date -Format s) backend reiniciado (exit/travado)"
    Start-Sleep -Seconds 5
}

