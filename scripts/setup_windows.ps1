# Setup AFFtool on Windows: check Python, create venv, install deps, verify DB.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
Write-Host "== AFFtool setup ==" -ForegroundColor Cyan

$py = Get-Command py -ErrorAction SilentlyContinue
if (-not $py) { $py = Get-Command python -ErrorAction SilentlyContinue }
if (-not $py) { throw "Không tìm thấy Python. Cài Python 3.13 từ https://www.python.org/downloads/windows/ (chọn 'Add to PATH')." }

$ver = & $py.Source --version 2>&1
Write-Host "Python: $ver"
if ($ver -notmatch "3\.(1[0-9]|[0-9])") { Write-Warning "Khuyến nghị Python 3.13." }

if (-not (Test-Path ".venv")) {
    Write-Host "Tạo virtual environment .venv ..."
    & $py.Source -m venv .venv
}
$venvPy = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { throw "Không tạo được .venv." }

Write-Host "Cài dependencies ..."
& $venvPy -m pip install --upgrade pip | Out-Null
if (Test-Path "requirements.txt") { & $venvPy -m pip install -r requirements.txt }
& $venvPy -m pip install pytest

Write-Host "Kiểm tra database ..."
if (-not (Test-Path "data")) { New-Item -ItemType Directory -Path "data" | Out-Null }
& $venvPy -c "from app import create_app; a=create_app(); print('DB OK:', a.config['DB_PATH'])"

Write-Host "`nĐã xong. Chạy scripts\start_afftool.bat để mở ứng dụng." -ForegroundColor Green
