@echo off
REM Stop AFFtool SAFELY: only the PID recorded in logs\afftool.pid, and only
REM after verifying it is a python process. Never kills by port number.
setlocal
cd /d "%~dp0.."
set "PIDFILE=logs\afftool.pid"
if not exist "%PIDFILE%" (
  echo Không thấy %PIDFILE% - AFFtool chưa được khởi động bằng launcher, không dừng tiến trình nào.
  exit /b 0
)
set /p AFFPID=<%PIDFILE%
if "%AFFPID%"=="" (
  echo PID file trống. Xóa file thủ công nếu cần.
  exit /b 1
)
REM Verify a process with this PID exists and is python.exe
tasklist /FI "PID eq %AFFPID%" /FO CSV | findstr /I "python" >nul
if errorlevel 1 (
  echo PID %AFFPID% không phải python/AFFtool (stale PID?) - không dừng.
  del "%PIDFILE%" >nul 2>&1
  exit /b 0
)
echo Đang dừng AFFtool PID %AFFPID% ...
taskkill /PID %AFFPID% >nul 2>&1
timeout /t 3 /nobreak >nul
tasklist /FI "PID eq %AFFPID%" /FO CSV | findstr "%AFFPID%" >nul
if not errorlevel 1 (
  echo Vẫn còn chạy, dùng /F ...
  taskkill /PID %AFFPID% /F >nul 2>&1
)
if exist "%PIDFILE%" del "%PIDFILE%" >nul 2>&1
echo Đã dừng AFFtool (hoặc tiến trình đã kết thúc).
exit /b 0
