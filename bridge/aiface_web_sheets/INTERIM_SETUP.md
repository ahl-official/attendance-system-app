# Interim: AiFace → Raw Google Sheet (no employee mapping yet)

This uses the confirmed **AiFace Embedded Web API** from your zip package.

## How it works

```
Salon PC (same LAN as scanner)
  → POST http://192.168.5.219/api  {"cmd":"getlog","index":0}
  → new punches only
  → Google Apps Script
  → Sheet tab: Raw_Attendance
```

No mapping to Salary Box `employees` / `attendance` yet. That comes later.

## One-time Google Sheet setup

1. Create a **new Google Spreadsheet** (or open a blank one) — keep it separate from Salary Box for now.
2. Extensions → Apps Script → paste `apps_script.gs` → Save.
3. Project Settings → Script properties → add:
   - `INGEST_SECRET` = any long random string
4. Deploy → New deployment → Web app  
   - Execute as: Me  
   - Who has access: Anyone (or Anyone with Google account)  
5. Copy the `/exec` URL.

## One-time PC setup (salon Lenovo on same network)

```bat
cd bridge\aiface_web_sheets
setup_windows.bat
```

Copy `.env.example` → `.env` and fill:

```text
AIFACE_IP=192.168.5.219
AIFACE_SN=AYTD26044332
AIFACE_WEB_PASSWORD=your_device_web_password
APPS_SCRIPT_URL=https://script.google.com/macros/s/..../exec
INGEST_SECRET=same_as_script_property
INITIAL_SYNC_MODE=new_only
POLL_INTERVAL_SECONDS=60
```

## Commands

| Action | Command |
|--------|---------|
| Test device | `probe_device.bat` |
| Sync once | `sync_once.bat` |
| Keep running | `run_forever.bat` |
| After wiping device logs | `reset_cursor.bat` then `sync_once.bat` |

## Confirmed live read (from this PC)

Device `AYTD26044332` responded successfully. Newest punches include enroll IDs like `1`, `4`, `100` with names such as `2`, `22`, `Saburi` — so the device is mid-reset. Use **real employee names** when re-enrolling so later mapping is easy.

## Later (Salary Box mapping)

When ready, we map `Raw_Attendance` rows (`Employee_ID` + `Employee_Name`) → Salary Box `employees` → write into `attendance`.
