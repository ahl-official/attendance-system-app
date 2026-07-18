@echo off
setlocal
REM Quick Tunnel supervisor. Uses ping-sleep instead of timeout so the
REM restart loop survives redirected/non-console stdin.
cd /d "%~dp0"

set "CLOUDFLARED=%~dp0cloudflared\cloudflared.exe"
set "ORIGIN=http://192.168.1.200:80"
set "LOG=%~dp0tunnel_runtime.log"
set "PIDFILE=%~dp0cloudflared.pid"

if not exist "%CLOUDFLARED%" (
  echo cloudflared not found: %CLOUDFLARED%>> "%LOG%"
  exit /b 1
)

:loop
echo ===== %date% %time% tunnel start origin=%ORIGIN% =====> "%LOG%"
"%CLOUDFLARED%" tunnel --no-autoupdate --url "%ORIGIN%" >> "%LOG%" 2>&1
set "RC=%ERRORLEVEL%"
echo ===== %date% %time% tunnel exited %RC%; restart in 5s =====>> "%LOG%"
REM ping-sleep: timeout.exe exits the whole cmd when stdin is redirected.
ping -n 6 127.0.0.1 >nul 2>&1
goto loop
