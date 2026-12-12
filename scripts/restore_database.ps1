# Restore AFFtool database from a Backup-API snapshot.
# Verifies integrity BEFORE touching the live DB, backs up the current DB first.
# -Yes skips the confirmation prompt (for automated/unattended runs).
param(
  [Parameter(Mandatory=$true)][string]$BackupFile,
  [switch]$Yes
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$db = Join-Path $root "data\affiliate.db"
if (-not (Test-Path $BackupFile)) { throw "Không thấy file backup: $BackupFile" }
$py = if (Test-Path (Join-Path $root ".venv\Scripts\python.exe")) { Join-Path $root ".venv\Scripts\python.exe" } else { "py" }
& $py -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); r=c.execute('PRAGMA integrity_check').fetchone()[0]; print('backup integrity:',r); assert r=='ok', r" $BackupFile
if ($LASTEXITCODE -ne 0) { throw "Backup integrity check FAILED - refusing to restore." }
if (-not $Yes) {
  if ((Read-Host "Ghi đè database hiện tại? (y/N)") -ne "y") { Write-Host "Đã hủy."; exit 0 }
}
if (Test-Path $db) {
  $safe = "$db.before-restore-$(Get-Date -Format 'yyyyMMdd-HHmmss')"
  & $py -c "import sqlite3,sys; src=sqlite3.connect(sys.argv[1]); dst=sqlite3.connect(sys.argv[2]); src.backup(dst); dst.commit(); dst.close(); src.close()" $db $safe
  Write-Host "Đã sao lưu DB hiện tại: $safe"
}
# Restore THROUGH the Backup API too (consistent, no partial file copy).
& $py -c "import sqlite3,sys,os; src=sqlite3.connect(sys.argv[1]); tmp=sys.argv[2]; dst=sqlite3.connect(tmp); src.backup(dst); dst.commit(); dst.close(); src.close(); os.replace(tmp, sys.argv[3])" $BackupFile "$db.restore-tmp" $db
& $py -c "import sqlite3,sys; c=sqlite3.connect(sys.argv[1]); r=c.execute('PRAGMA integrity_check').fetchone()[0]; print('restored integrity:',r); print('products:', c.execute('select count(*) from products').fetchone()[0]); assert r=='ok', r" $db
if ($LASTEXITCODE -ne 0) { throw "Restored DB integrity FAILED." }
Write-Host "Khôi phục xong. Khởi động lại AFFtool." -ForegroundColor Green
