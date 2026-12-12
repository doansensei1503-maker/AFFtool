# Create Windows shortcuts so the user can run AFFtool WITHOUT opening an IDE.
# - Desktop + Start Menu shortcut -> start_afftool.bat
# ASCII-only output text (PowerShell 5.1 ANSI parsing of BOM-less files).
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$target = Join-Path $root "scripts\start_afftool.bat"
if (-not (Test-Path $target)) { throw "Missing launcher: $target" }

$shell = New-Object -ComObject WScript.Shell
$made = @()
foreach ($dir in @([Environment]::GetFolderPath("Desktop"),
                   [Environment]::GetFolderPath("Programs"))) {
  if (-not $dir) { continue }
  $lnk = Join-Path $dir "AFFtool.lnk"
  $s = $shell.CreateShortcut($lnk)
  $s.TargetPath = $target
  $s.WorkingDirectory = $root
  $s.Description = "AFFtool - AI Affiliate Business OS (Mon Dang Mua)"
  $s.Save()
  $made += $lnk
}
$made | ForEach-Object { Write-Host "Shortcut: $_" }
Write-Host "Done. Double-click AFFtool on the Desktop to start (no IDE needed)." -ForegroundColor Green
