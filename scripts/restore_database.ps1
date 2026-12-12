# Restore the AFFtool database from a backup (backs up the current DB first).
param([Parameter(Mandatory=$true)][string]$BackupFile)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$db = Join-Path $root "data\affiliate.db"
if (-not (Test-Path $BackupFile)) { throw "Không thấy file backup: $BackupFile" }
$py = if (Test-Path (Join-Path $root ".venv\Scripts\python.exe")) { Join-Path $root ".venv\Scripts\python.exe" } else { "py" }
& $py -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print('backup integrity:', c.execute('PRAGMA integrity_check').fetchone()[0])" $BackupFile
if ((Read-Host "Ghi đè database hiện tại? (y/N)") -ne "y") { Write-Host "Đã hủy."; exit 0 }
if (Test-Path $db) {
  $safe = "$db.before-restore-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
  Copy-Item $db $safe
  Write-Host "Đã sao lưu DB hiện tại: $safe"
}
Copy-Item $BackupFile $db -Force
& $py -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); print('restored integrity:', c.execute('PRAGMA integrity_check').fetchone()[0]); print('products:', c.execute('select count(*) from products').fetchone()[0])" $db
Write-Host "Khôi phục xong." -ForegroundColor Green
