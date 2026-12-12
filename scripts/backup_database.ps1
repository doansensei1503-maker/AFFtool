# Backup the AFFtool SQLite database with an integrity check.
param([string]$OutDir = "backups")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$db = Join-Path $root "data\affiliate.db"
if (-not (Test-Path $db)) { throw "Không thấy database: $db" }
$dest = Join-Path $root $OutDir
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$file = Join-Path $dest "affiliate-$stamp.db"
Copy-Item $db $file
$py = if (Test-Path (Join-Path $root ".venv\Scripts\python.exe")) { Join-Path $root ".venv\Scripts\python.exe" } else { "py" }
& $py -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print('integrity:', c.execute('PRAGMA integrity_check').fetchone()[0])" $file
Write-Host "Đã sao lưu: $file" -ForegroundColor Green
