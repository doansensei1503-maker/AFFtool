@echo off
chcp 65001 >nul
REM Stop AFFtool SAFELY: only the PID recorded in logs\afftool.pid, and only
REM after verifying it is a python process. Never kills by port number.
setlocal
cd /d "%~dp0.."
set "PIDFILE=logs\afftool.pid"
if not exist "%PIDFILE%" (
  echo Khong thay %PIDFILE% - AFFtool chua duoc khoi dong bang launcher. Khong dung tien trinh nao.
  exit /b 0
)
set /p AFFPID=<%PIDFILE%
if "%AFFPID%"=="" (
  echo PID file trong. Xoa file thu cong neu can.
  exit /b 1
)
REM Verify a process with this PID exists and is python.exe
tasklist /FI "PID eq %AFFPID%" /FO CSV | findstr /I "python" >nul
if errorlevel 1 (
  echo PID %AFFPID% khong phai python/AFFtool - co the la PID cu. Khong dung tien trinh nao.
  del "%PIDFILE%" >nul 2>&1
  exit /b 0
)
echo Dang dung AFFtool PID %AFFPID% ...
taskkill /PID %AFFPID% >nul 2>&1
REM 'timeout' fails when stdin is redirected; ping works everywhere.
ping -n 4 127.0.0.1 >nul
tasklist /FI "PID eq %AFFPID%" /FO CSV | findstr "%AFFPID%" >nul
if not errorlevel 1 (
  echo Van con chay, dung /F ...
  taskkill /PID %AFFPID% /F >nul 2>&1
)
if exist "%PIDFILE%" del "%PIDFILE%" >nul 2>&1
echo Da dung AFFtool hoac tien trinh da ket thuc.
exit /b 0
