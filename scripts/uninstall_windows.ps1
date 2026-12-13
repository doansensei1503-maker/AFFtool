# Uninstall the AFFtool Windows desktop app.
# Removes ONLY the installed program directory and its shortcuts.
# NEVER removes %LOCALAPPDATA%\AFFtool (database, secrets, settings).
$ErrorActionPreference = 'Stop'
$installDir = Join-Path $env:LOCALAPPDATA 'Programs\AFFtool'
$dataDir = Join-Path $env:LOCALAPPDATA 'AFFtool'
$procs = @(Get-Process -Name 'AFFtool' -ErrorAction SilentlyContinue)
if ($procs.Count) { throw 'AFFtool is running. Close it before uninstalling.' }

$shell = New-Object -ComObject WScript.Shell
foreach ($dir in @([Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs'))) {
  if (-not $dir) { continue }
  $lnk = Join-Path $dir 'AFFtool.lnk'
  if (Test-Path $lnk) { Remove-Item -Path $lnk -Force }
}
if (Test-Path $installDir) { Remove-Item -Path $installDir -Recurse -Force }
Write-Host 'AFFtool uninstalled.'
Write-Host "Database, credentials and settings preserved at: $dataDir"
