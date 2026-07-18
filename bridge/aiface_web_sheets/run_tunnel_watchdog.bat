@echo off
setlocal
REM Watch the Quick Tunnel URL and update/restart the VPS pull service.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" exit /b 1
:loop
".venv\Scripts\python.exe" _tunnel_url_watchdog.py >> tunnel_watchdog.log 2>&1
REM ping-sleep: timeout.exe exits the whole cmd when stdin is redirected.
ping -n 16 127.0.0.1 >nul 2>&1
goto loop
