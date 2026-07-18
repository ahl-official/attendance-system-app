# SalaryBox scanner Quick Tunnel

This setup runs only two lightweight processes on the salon laptop:

1. `cloudflared tunnel --url http://192.168.1.200:80`
2. `_tunnel_url_watchdog.py`

The Python attendance bridge is disabled. The VPS service
`salarybox-aiface-sync` pulls `getlog` through the current Quick Tunnel URL.

> A Quick Tunnel is temporary and publicly exposes the scanner HTTP service.
> The watchdog handles URL changes, but a named Cloudflare Tunnel with Access
> should replace this for long-term production security.

## One-time installation

Open PowerShell in this directory:

```powershell
cd "C:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets"
```

Verify the scanner and cloudflared:

```powershell
Test-NetConnection 192.168.1.200 -Port 80
.\cloudflared\cloudflared.exe --version
```

Create the unattended watchdog SSH key:

```powershell
ssh-keygen --% -q -t ed25519 -f vps_tunnel_watchdog_ed25519 -N "" -C salarybox-tunnel-watchdog
```

Install the public key on the VPS (the current root password is prompted once):

```powershell
Get-Content ".\vps_tunnel_watchdog_ed25519.pub" |
  ssh root@103.204.169.245 "umask 077; mkdir -p /root/.ssh; cat >> /root/.ssh/authorized_keys"
```

Install and immediately start both Windows tasks:

```powershell
.\.venv\Scripts\python.exe .\_install_cloudflare_tunnel_tasks.py
```

The installer also:

- kills every `aiface_web_to_sheets.py` process;
- disables old LAN bridge tasks;
- creates `SalaryBoxCloudflareTunnel`;
- creates `SalaryBoxTunnelWatchdog`.

If Windows denies Task Scheduler changes, the installer falls back to this
per-user Startup entry:

```text
%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\SalaryBoxCloudflareTunnel.cmd
```

Both mechanisms start at Windows sign-in, so no manual action is required.

## Verification

```powershell
Get-Content .\tunnel_runtime.log -Wait
Get-Content .\tunnel_watchdog.log -Wait
schtasks /Query /TN SalaryBoxCloudflareTunnel /V /FO LIST
schtasks /Query /TN SalaryBoxTunnelWatchdog /V /FO LIST
Get-Item "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\Startup\SalaryBoxCloudflareTunnel.cmd"
```

VPS verification:

```powershell
ssh -i ".\vps_tunnel_watchdog_ed25519" root@103.204.169.245 `
  "grep -E '^(AIFACE_BASE_URL|AIFACE_IP|AIFACE_SN|POLL_INTERVAL_SECONDS)=' /opt/salary-box-aiface-sync/.env; systemctl is-enabled salarybox-aiface-sync; systemctl is-active salarybox-aiface-sync; journalctl -u salarybox-aiface-sync -n 30 --no-pager"
```

Expected environment values:

```text
AIFACE_BASE_URL=https://<current-random-name>.trycloudflare.com
AIFACE_IP=192.168.1.200
AIFACE_SN=AYTD26044332
POLL_INTERVAL_SECONDS=60
```

## Manual restart

```powershell
schtasks /End /TN SalaryBoxCloudflareTunnel
schtasks /End /TN SalaryBoxTunnelWatchdog
schtasks /Run /TN SalaryBoxCloudflareTunnel
schtasks /Run /TN SalaryBoxTunnelWatchdog
```

The tunnel receives a new URL after restart. The watchdog validates that URL,
updates the VPS environment, enables `salarybox-aiface-sync`, and restarts it.
