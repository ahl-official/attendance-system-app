@echo off
REM Forward laptop:19200 -> scanner:80 so the VPS can reach the AiFace
REM device through Tailscale using http://<LAPTOP-TAILSCALE-IP>:19200
setlocal
set "SCANNER_IP=192.168.1.200"
set "LISTEN_PORT=19200"

net session >nul 2>&1
if errorlevel 1 (
  echo ERROR: Run this script as Administrator.
  exit /b 1
)

netsh interface portproxy delete v4tov4 listenport=%LISTEN_PORT% listenaddress=0.0.0.0 >nul 2>&1
netsh interface portproxy add v4tov4 listenport=%LISTEN_PORT% listenaddress=0.0.0.0 connectport=80 connectaddress=%SCANNER_IP%
if errorlevel 1 (
  echo ERROR: Failed to create portproxy rule.
  exit /b 1
)

REM Allow inbound Tailscale/LAN traffic to the forward port.
netsh advfirewall firewall delete rule name="SalaryBox Scanner Tailscale Forward" >nul 2>&1
netsh advfirewall firewall add rule name="SalaryBox Scanner Tailscale Forward" dir=in action=allow protocol=TCP localport=%LISTEN_PORT%

echo Portproxy active:
netsh interface portproxy show v4tov4
echo.
echo Firewall rule: SalaryBox Scanner Tailscale Forward
exit /b 0
