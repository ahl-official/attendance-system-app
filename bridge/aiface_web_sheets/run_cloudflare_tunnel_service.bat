@echo off
REM Silent Cloudflare tunnel for Task Scheduler
cd /d "%~dp0"
if not exist "cloudflared\cloudflared.exe" exit /b 1
:loop
echo ===== %date% %time% tunnel start =====>> tunnel_log.txt
"cloudflared\cloudflared.exe" tunnel --no-autoupdate --url http://192.168.5.229:80 >> tunnel_log.txt 2>&1
echo ===== %date% %time% tunnel exited %ERRORLEVEL% — restart in 5s =====>> tunnel_log.txt
timeout /t 5 /nobreak >nul
goto loop
