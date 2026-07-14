@echo off
REM Silent continuous sync for Task Scheduler — restarts if python exits
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" exit /b 1

:loop
echo ===== %date% %time% sync start =====>> sync_log.txt
".venv\Scripts\python.exe" aiface_web_to_sheets.py >> sync_log.txt 2>&1
echo ===== %date% %time% sync exited code=%ERRORLEVEL% — restart in 5s =====>> sync_log.txt
timeout /t 5 /nobreak >nul
goto loop
