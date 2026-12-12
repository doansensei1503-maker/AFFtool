# Diagnose AFFtool runtime: Python, venv, DB, port, health, AI config (no secrets).
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
Write-Host "== AFFtool diagnose ==" -ForegroundColor Cyan
$py = if (Test-Path ".venv\Scripts\python.exe") { ".venv\Scripts\python.exe" } else { "py" }
Write-Host "Python: $(& $py --version 2>&1)"
Write-Host "DB file: $(Test-Path 'data\affiliate.db')"
$listening = netstat -ano | Select-String ":5000\s.*LISTENING"
Write-Host "Port 5000 listening: $([bool]$listening)"
try {
  $h = Invoke-RestMethod -Uri "http://127.0.0.1:5000/api/health" -TimeoutSec 3
  Write-Host "Health: $($h.status) · version $($h.version) · db $($h.database.status) writable=$($h.database.writable)"
  Write-Host "AI providers: $($h.ai.providers -join ', ') · mock_only=$($h.ai.mock_only)"
  Write-Host "Extension pairing configured: $($h.extension.pairing_token_configured)"
} catch { Write-Host "Health: KHÔNG kết nối được (app chưa chạy?)" -ForegroundColor Yellow }
Write-Host "Logs: logs\afftool.log"
