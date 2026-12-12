@echo off
REM Start AFFtool (local Flask server) and open the browser.
setlocal
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (set PY=.venv\Scripts\python.exe) else (set PY=py)
%PY% scripts\run_server.py
