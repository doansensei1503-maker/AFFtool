# Create Windows shortcuts directly to the packaged AFFtool desktop app.
# No CMD window, no browser, no IDE. Run after scripts/build_desktop.py or
# scripts/install_windows.ps1.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$installed = Join-Path $env:LOCALAPPDATA 'Programs\AFFtool\AFFtool.exe'
$built = Join-Path $root 'dist\AFFtool\AFFtool.exe'
if (Test-Path $installed) { $target = $installed; $workDir = Split-Path -Parent $installed }
elseif (Test-Path $built) { $target = $built; $workDir = Split-Path -Parent $built }
else { throw "Missing AFFtool.exe. Run scripts/build_desktop.py or scripts/install_windows.ps1 first." }

$shell = New-Object -ComObject WScript.Shell
$made = @()
foreach ($dir in @([Environment]::GetFolderPath('Desktop'),
                   [Environment]::GetFolderPath('Programs'))) {
  if (-not $dir) { continue }
  $lnk = Join-Path $dir 'AFFtool.lnk'
  $s = $shell.CreateShortcut($lnk)
  $s.TargetPath = $target
  $s.WorkingDirectory = $workDir
  $s.Description = 'AFFtool - Affiliate Intelligence'
  $s.IconLocation = $target
  $s.Save()
  $made += $lnk
}
$made | ForEach-Object { Write-Host "Shortcut: $_" }
Write-Host "Done. Double-click AFFtool to open its own window." -ForegroundColor Green
