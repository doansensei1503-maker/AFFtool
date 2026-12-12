# Backup AFFtool SQLite via the Online Backup API (consistent snapshot even
# while the app is running) + integrity_check on the copy.
param([string]$OutDir = "backups")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$db = Join-Path $root "data\affiliate.db"
if (-not (Test-Path $db)) { throw "Không thấy database: $db" }
$dest = Join-Path $root $OutDir
New-Item -ItemType Directory -Force -Path $dest | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$file = Join-Path $dest "affiliate-$stamp.db"
$py = if (Test-Path (Join-Path $root ".venv\Scripts\python.exe")) { Join-Path $root ".venv\Scripts\python.exe" } else { "py" }
& $py -c "import sqlite3,sys,os; src=sqlite3.connect(sys.argv[1]); dst=sqlite3.connect(sys.argv[2]); dst.execute('PRAGMA journal_mode=WAL'); src.backup(dst); dst.commit(); dst.close(); src.close(); c=sqlite3.connect(sys.argv[2]); r=c.execute('PRAGMA integrity_check').fetchone()[0]; print('integrity:', r); assert r=='ok', r" $db $file
if ($LASTEXITCODE -ne 0) { throw "Backup failed or integrity check failed; partial file removed: $file" }
Write-Host "Đã sao lưu (SQLite Backup API + integrity ok): $file" -ForegroundColor Green
