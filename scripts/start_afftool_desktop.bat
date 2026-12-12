@echo off
chcp 65001 >nul
REM Native desktop window (WebView2). No browser tabs, no IDE, no terminal needed.
cd /d "%~dp0.."
py scripts\desktop_app.py
if errorlevel 1 pause
