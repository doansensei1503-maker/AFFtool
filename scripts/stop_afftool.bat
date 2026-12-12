@echo off
REM Stop AFFtool running on 127.0.0.1:5000.
setlocal
for /f "tokens=5" %%p in ('netstat -ano ^| findstr ":5000" ^| findstr "LISTENING"') do (
  echo Stopping PID %%p
  taskkill /PID %%p /F
)
