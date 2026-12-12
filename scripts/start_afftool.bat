@echo off
REM Start AFFtool: single instance via launcher PID file; browser opens only
REM after /api/health verifies this app.
setlocal
cd /d "%~dp0.."
if exist ".venv\Scripts\python.exe" (set PY=.venv\Scripts\python.exe) else (set PY=py)
%PY% scripts\run_server.py
exit /b %ERRORLEVEL%
