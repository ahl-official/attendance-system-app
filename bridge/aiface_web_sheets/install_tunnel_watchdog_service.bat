@echo off
:: Run as Administrator — installs SalaryBoxTunnelWatchdog Windows Service
cd /d "%~dp0"
".venv\Scripts\python.exe" "_install_tunnel_watchdog_service.py"
echo.
pause
