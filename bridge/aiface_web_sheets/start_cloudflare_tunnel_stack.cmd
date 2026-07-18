@echo off
setlocal
set "ROOT=C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets"

REM Kill stale copies so we never accumulate duplicate supervisors.
powershell.exe -NoProfile -Command ^
  "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like '*run_cloudflare_tunnel_service.bat*' -or $_.CommandLine -like '*run_tunnel_watchdog.bat*' -or ($_.Name -eq 'cloudflared.exe') -or ($_.CommandLine -like '*_tunnel_url_watchdog.py*') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"

ping -n 3 127.0.0.1 >nul 2>&1

start "SalaryBox Cloudflare Tunnel" /min cmd.exe /c "\"%ROOT%\run_cloudflare_tunnel_service.bat\""
start "SalaryBox Tunnel Watchdog" /min cmd.exe /c "\"%ROOT%\run_tunnel_watchdog.bat\""
