# Install the packaged AFFtool Windows desktop app.
# - Copies dist/AFFtool (built by scripts/build_desktop.py) to LOCALAPPDATA.
# - Creates Desktop + Start Menu shortcuts that target AFFtool.exe directly.
# - Never touches %LOCALAPPDATA%\AFFtool where database, secrets and settings live.
# - No CMD window, no browser launch, no IDE requirement.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$bundle = Join-Path $root 'dist\AFFtool'
$exe = Join-Path $bundle 'AFFtool.exe'
if (-not (Test-Path $exe)) { throw "Missing packaged app: $exe. Run scripts/build_desktop.py first." }

$installDir = Join-Path $env:LOCALAPPDATA 'Programs\AFFtool'
$dataDir = Join-Path $env:LOCALAPPDATA 'AFFtool'
New-Item -ItemType Directory -Force -Path $installDir | Out-Null
# Data and credentials stay in a separate directory and are never copied or deleted.
if (-not (Test-Path $dataDir)) { New-Item -ItemType Directory -Force -Path $dataDir | Out-Null }

Copy-Item -Path (Join-Path $bundle '*') -Destination $installDir -Recurse -Force
$targetExe = Join-Path $installDir 'AFFtool.exe'
if (-not (Test-Path $targetExe)) { throw "Install failed: $targetExe" }

$shell = New-Object -ComObject WScript.Shell
$shortcuts = @(
  (Join-Path ([Environment]::GetFolderPath('Desktop')) 'AFFtool.lnk'),
  (Join-Path ([Environment]::GetFolderPath('Programs')) 'AFFtool.lnk')
)
foreach ($lnk in $shortcuts) {
  if (-not $lnk) { continue }
  $s = $shell.CreateShortcut($lnk)
  $s.TargetPath = $targetExe
  $s.WorkingDirectory = $installDir
  $s.Description = 'AFFtool - Affiliate Intelligence'
  $s.IconLocation = $targetExe
  $s.Save()
  Write-Host "Shortcut: $lnk"
}

Write-Host 'AFFtool installed.'
Write-Host "App: $targetExe"
Write-Host "Data preserved at: $dataDir"
