@echo off
REM Expose AiFace web API (192.168.5.229) through Cloudflare Tunnel.
REM VPS syncs via the public trycloudflare URL — keep this running on salon LAN.
cd /d "%~dp0"
if not exist "cloudflared\cloudflared.exe" (
  echo cloudflared.exe missing. Run setup first.
  exit /b 1
)
echo Starting Cloudflare tunnel to http://192.168.5.229 ...
"cloudflared\cloudflared.exe" tunnel --no-autoupdate --url http://192.168.5.229:80
