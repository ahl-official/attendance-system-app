# SalaryBox Tailscale permanent scanner link

This replaces Cloudflare Quick Tunnel. The laptop reaches out through Tailscale;
the VPS then polls the scanner via a fixed laptop Tailscale IP + portproxy.

## Architecture

```
Scanner 192.168.1.200:80
        ^
        | LAN
Salon laptop (Tailscale) :19200  --portproxy--> scanner:80
        ^
        | Tailscale private mesh (works through CGNAT)
VPS salarybox-aiface-sync
  AIFACE_BASE_URL=http://<LAPTOP-TAILSCALE-IP>:19200
```

## Status so far

- Tailscale **1.98.9 is installed on the VPS** (`tailscaled` enabled).
- Windows helpers are ready in this folder:
  - `scanner_forward.bat`
  - `install_scanner_forward_task.bat`
  - `_configure_tailscale_sync.py`

## Step 1 — Authorize the VPS (do this now)

SSH to the VPS and run:

```bash
tailscale up
```

Open the printed `https://login.tailscale.com/a/...` URL in a browser, create/sign into a free Tailscale account, and authorize the machine.

Then:

```bash
tailscale ip -4
tailscale status
```

Write down the VPS Tailscale IP.

## Step 2 — Install Tailscale on the salon laptop

Download: https://tailscale.com/download/windows

Install, then sign in with the **same Tailscale account**.

In the Tailscale tray app, note the laptop IPv4 (`100.x.x.x`).

## Step 3 — Install scanner port forward on the laptop

Open **Administrator** Command Prompt:

```bat
cd /d "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets"
install_scanner_forward_task.bat
```

This:

- creates `0.0.0.0:19200 -> 192.168.1.200:80`
- opens Windows Firewall for TCP 19200
- installs `SalaryBoxScannerPortForward` to run at boot as SYSTEM

Verify:

```bat
netsh interface portproxy show v4tov4
```

## Step 4 — Local smoke test

From the laptop:

```bat
curl http://127.0.0.1:19200/logview.html
```

You should get the scanner web page (or a login redirect), not a connection error.

## Step 5 — Point the VPS sync service at Tailscale

From the laptop (PowerShell in this folder), after you know the laptop Tailscale IP:

```powershell
.\.venv\Scripts\python.exe .\_configure_tailscale_sync.py 100.x.x.x
```

That updates `/opt/salary-box-aiface-sync/.env`:

```env
AIFACE_BASE_URL=http://100.x.x.x:19200
AIFACE_IP=192.168.1.200
AIFACE_SN=AYTD26044332
POLL_INTERVAL_SECONDS=60
```

and restarts `salarybox-aiface-sync`.

## Step 6 — Verify

On VPS:

```bash
curl -I http://<LAPTOP-TAILSCALE-IP>:19200/logview.html
systemctl status salarybox-aiface-sync --no-pager
journalctl -u salarybox-aiface-sync -n 40 --no-pager
```

## Disable the old Cloudflare stack

Once Tailscale works, stop Quick Tunnel processes and remove the Startup shortcut:

```powershell
Get-CimInstance Win32_Process | Where-Object {
  $_.CommandLine -match 'cloudflared|run_cloudflare|_tunnel_url_watchdog|run_tunnel_watchdog'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }

Remove-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\SalaryBoxCloudflareTunnel.cmd" -ErrorAction SilentlyContinue
```

Keep `salarybox-map-raw.timer` enabled; it still maps `Raw_Attendance` into monthly tabs.
