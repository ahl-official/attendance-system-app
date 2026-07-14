# Cloudflare Tunnel setup (VPS pulls AiFace)

## How it works now

```
Salon Wi‑Fi PC (must stay on OR replace with mini PC)
  └── cloudflared  →  Cloudflare  →  public https://….trycloudflare.com
                                              ↑
VPS systemd: salarybox-aiface-sync
  └── polls getlog every 30s via that URL → Raw_Attendance
```

- **LAN Python sync is DISABLED** (`SalaryBoxAiFaceSync`)
- **Tunnel agent on salon:** task `SalaryBoxCloudflareTunnel`
- **Sync brain on VPS:** `salarybox-aiface-sync`

## Important

1. Quick tunnels (`*.trycloudflare.com`) **change URL when cloudflared restarts**.
   After a PC reboot, update VPS:
   ```bat
   set VPS_PASS=your_vps_password
   .venv\Scripts\python.exe _tunnel_url_watchdog.py
   ```
   Or re-run `_vps_deploy_tunnel_sync.py` with the new `AIFACE_BASE_URL`.

2. For a **stable hostname**, create a named Cloudflare Tunnel (needs a Cloudflare account + domain) and put that URL in VPS `.env` as `AIFACE_BASE_URL`.

3. Something on the salon LAN must keep `cloudflared` running. The VPS cannot reach `192.168.5.229` alone.

## Test

1. Confirm cloudflared is running on the salon PC.
2. Face scan once.
3. Within ~30–60s a new row should appear on **Raw_Attendance**.
4. Check VPS: `journalctl -u salarybox-aiface-sync -f`
