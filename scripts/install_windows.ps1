# Install the packaged AFFtool Windows desktop app.
# - Verifies the bundle SHA256SUMS manifest BEFORE installing.
# - Refuses to update while AFFtool is running.
# - Staged copy + atomic-ish swap with rollback on failure.
# - Never touches %LOCALAPPDATA%\AFFtool where database, secrets and settings live.
# - No CMD window, no browser launch, no IDE requirement.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$bundle = Join-Path $root 'dist\AFFtool'
$exe = Join-Path $bundle 'AFFtool.exe'
$manifest = Join-Path $bundle 'SHA256SUMS'
if (-not (Test-Path $exe)) { throw "Missing packaged app: $exe. Run scripts/build_desktop.py first." }
if (-not (Test-Path $manifest)) { throw "Missing bundle checksum manifest: $manifest" }

function Test-BundleChecksums([string]$dir, [string]$sumsPath) {
  $bad = @()
  foreach ($line in (Get-Content $sumsPath)) {
    if ($line -notmatch '^([0-9a-fA-F]{64})\s+(.+)$') { continue }
    $expected = $Matches[1].ToLowerInvariant()
    $relative = $Matches[2].Trim()
    $file = Join-Path $dir $relative
    if (-not (Test-Path $file)) { $bad += "missing $relative"; continue }
    $actual = (Get-FileHash -Algorithm SHA256 -Path $file).Hash.ToLowerInvariant()
    if ($actual -ne $expected) { $bad += "mismatch $relative" }
  }
  if ($bad.Count) { throw "Bundle checksum verification failed: $($bad -join '; ')" }
}
function Assert-AppNotRunning {
  $procs = @(Get-Process -Name 'AFFtool' -ErrorAction SilentlyContinue)
  if ($procs.Count) { throw 'AFFtool is running. Close it before updating.' }
}

# Verify the source bundle before any filesystem mutation.
Test-BundleChecksums $bundle $manifest
Assert-AppNotRunning

$installDir = Join-Path $env:LOCALAPPDATA 'Programs\AFFtool'
$dataDir = Join-Path $env:LOCALAPPDATA 'AFFtool'
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$stage = Join-Path $env:LOCALAPPDATA "Programs\AFFtool-stage-$stamp"
$backup = Join-Path $env:LOCALAPPDATA "Programs\AFFtool-backup-$stamp"
if (-not (Test-Path $dataDir)) { New-Item -ItemType Directory -Force -Path $dataDir | Out-Null }

try {
  New-Item -ItemType Directory -Force -Path $stage | Out-Null
  Copy-Item -Path (Join-Path $bundle '*') -Destination $stage -Recurse -Force
  Test-BundleChecksums $stage (Join-Path $stage 'SHA256SUMS')

  if (Test-Path $installDir) { Move-Item -Path $installDir -Destination $backup }
  try {
    Move-Item -Path $stage -Destination $installDir
    $targetExe = Join-Path $installDir 'AFFtool.exe'
    if (-not (Test-Path $targetExe)) { throw "Install failed: $targetExe" }
    Test-BundleChecksums $installDir (Join-Path $installDir 'SHA256SUMS')
  } catch {
    # Rollback to the exact previous install before reporting failure.
    if (-not (Test-Path $installDir) -and (Test-Path $backup)) { Move-Item -Path $backup -Destination $installDir }
    throw
  }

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
  if (Test-Path $backup) { Remove-Item -Path $backup -Recurse -Force }
  Write-Host 'AFFtool installed (checksum verified, staged swap).'
  Write-Host "App: $targetExe"
  Write-Host "Data preserved at: $dataDir"
} catch {
  if (Test-Path $stage) { Remove-Item -Path $stage -Recurse -Force -ErrorAction SilentlyContinue }
  Write-Error $_
  throw
}
