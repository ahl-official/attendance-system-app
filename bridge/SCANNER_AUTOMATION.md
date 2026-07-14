# Salon Face Scanner — Fully Automatic Setup

**Goal:** Every face scan on the AiFace device writes directly to your Google Sheet. No manual CSV exports or uploads.

## How it works

```
Face scan on device (192.168.5.229)
    → pushes to 103.204.169.245:8002/iclock/cdata
    → VPS maps scanner ID → employee name
    → writes row to attendance / Raw_Attendance
    → App shows attendance within ~1 minute
```

## One-time setup on the AiFace device

1. Open **AI Biometric Device Management System** on the salon PC.
2. Go to **System → Communication** (or **COMM → Cloud Server** on the device screen).
3. Set:
   - **Server:** `103.204.169.245`
   - **Port:** `8002`
   - **Server Reg:** Yes
   - **Domain:** No
   - **HTTPS:** Off (if available)
4. Save and **reboot** the device.
5. Ensure the device has internet (Ethernet cable to router with internet, or WiFi).

After this, **every punch is automatic forever**.

## Verify it is working

1. Open **Admin → Settings → Salon Face Scanner (Automatic)** in the app.
2. Do one test face scan on the device.
3. Within ~1 minute you should see:
   - "Last device contact" updated
   - "Last punch synced" updated
   - New row in Google Sheet **attendance** tab

## Employee name matching

Scanner user IDs (e.g. `373848`) are **not** the same as sheet employee IDs. The system maps automatically:

1. Device sends user list (PIN + name) on first sync → saved and matched to Salon employees by name.
2. On each punch, scanner PIN is resolved via that map.
3. Partial name matches work (e.g. `Bindu Alc` → full name in sheet).

## Fallback: LAN bridge (only if device cannot reach internet)

If the scanner cannot push to the cloud, run on a salon PC on the same network:

```bat
bridge\start_realtime_sync.bat
```

Or install as Windows scheduled task (runs at login):

```powershell
powershell -ExecutionPolicy Bypass -File bridge\install_realtime_sync.ps1
```

Set `SCANNER_API_KEY` on the VPS and in the `.env` file next to the bridge script.

## Deploy latest code

App is hosted on the VPS (`http://103.204.169.245:8002`), not Vercel.

```bash
# from attendance-app/frontend
npm run build
# then run bridge/aiface_web_sheets/_vps_full_deploy.py with VPS_PASS set
```

Required VPS env (systemd):
- `GOOGLE_SPREADSHEET_ID`
- `GOOGLE_SHEETS_CREDS_JSON`

Optional (LAN bridge only):
- `SCANNER_API_KEY`
