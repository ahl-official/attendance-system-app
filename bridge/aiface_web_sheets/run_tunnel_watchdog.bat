@echo off
REM Watch quick-tunnel URL and push it to VPS .env when it changes.
cd /d "%~dp0"
:loop
".venv\Scripts\python.exe" _tunnel_url_watchdog.py
timeout /t 20 /nobreak >nul
goto loop
