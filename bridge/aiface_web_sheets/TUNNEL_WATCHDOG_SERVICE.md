# Tunnel URL Watchdog (Windows Service)

Keeps VPS `salarybox-aiface-sync` pointed at the live Quick Tunnel URL.

## How it works

1. `cloudflared` Windows Service runs: `tunnel --url http://192.168.1.200:80`
2. Metrics at `http://127.0.0.1:20241/metrics` expose:
   `cloudflared_tunnel_user_hostnames_counts{userHostname="https://….trycloudflare.com"}`
3. `SalaryBoxTunnelWatchdog` polls every **30 seconds**
4. On URL change → SSH (ed25519 key) → update `/opt/salary-box-aiface-sync/.env` → `systemctl restart salarybox-aiface-sync`

## One-time install (Administrator PowerShell)

```powershell
cd "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets"

# Or right-click install_tunnel_watchdog_service.bat → Run as administrator
.\.venv\Scripts\python.exe .\_install_tunnel_watchdog_service.py
```

What the installer does:

- Ensures `vps_tunnel_watchdog_ed25519` exists and is authorized on the VPS
- Downloads NSSM into `.\nssm\`
- Writes wrapper `C:\ProgramData\SalaryBox\run_tunnel_watchdog.cmd` (avoids path-with-spaces bugs)
- Creates Windows Service **SalaryBoxTunnelWatchdog** (Automatic, depends on `cloudflared`)
- Removes old logon tasks / Startup shortcuts that conflict
- Starts the service and runs one immediate sync

**Already installed on this laptop** — expect:

```text
sc query SalaryBoxTunnelWatchdog  →  STATE: 4 RUNNING
```

## Verify

```powershell
sc.exe query cloudflared
sc.exe query SalaryBoxTunnelWatchdog
curl.exe -s http://127.0.0.1:20241/metrics | findstr userHostname
Get-Content .\tunnel_watchdog.log -Tail 20

ssh -i .\vps_tunnel_watchdog_ed25519 root@103.204.169.245 `
  "grep ^AIFACE_BASE_URL= /opt/salary-box-aiface-sync/.env; systemctl is-active salarybox-aiface-sync"
```

Manual one-shot sync (no service needed):

```powershell
.\.venv\Scripts\python.exe .\_tunnel_url_watchdog.py --once
```

## Limits

- Laptop must stay **powered on** and online (same as cloudflared).
- Quick Tunnel URLs still change on restart; the watchdog auto-updates the VPS.
- For a permanent hostname (no URL churn), use a **named** Cloudflare Tunnel + your own domain instead.
