# Salary Box / Attendance System — Project Handoff

**Date:** 18 Jul 2026  
**Repo:** https://github.com/ahl-official/attendance-system-app  
**Branch:** `main` @ `d6e5a58`  
**Local path:** `c:\Users\HP\Desktop\attendance system app\attendance-app`  
**Prod app:** https://103.204.169.245.sslip.io  

This handoff covers what was built, how it fits together, and what to touch next. Do **not** commit secrets; prefer VPS env files and gitignored local keys.

---

## 1. What this product is

**Salary Box** is an attendance + payroll PWA for Aesthetique / Hair Scalp Trading Co:

- Employees mark attendance / apply leave
- Admins manage staff, attendance, payroll, deductions, lifecycle, WhatsApp approvals
- Face scanner (Salon) punches flow into Google Sheets via bridge + VPS
- Payroll is computed from Sheets attendance + leave + WhatsApp approval rules

**Branches:** Salon vs Back Office (different late / WhatsApp payroll rules).

---

## 2. Stack

| Layer | Tech |
|--------|------|
| Frontend | React (Vite), PWA |
| Backend | FastAPI (`backend/`), served on VPS as `salarybox-app` |
| Database | Google Sheets (spreadsheet ID below) |
| Face scanner bridge | Windows PC scripts in `bridge/aiface_web_sheets/` |
| Scanner tunnel | Cloudflare named tunnel → `https://scanner.hairscalptradingco.com` |
| WhatsApp | WAHA (`https://waha.hairscalptradingco.com`), session `ahlaiteam` |

---

## 3. Production infrastructure

### Hosts / URLs

| What | Value |
|------|--------|
| VPS | `103.204.169.245` |
| App (HTTPS) | `https://103.204.169.245.sslip.io` |
| WhatsApp webhook | `https://103.204.169.245.sslip.io/api/whatsapp/webhook` |
| Scanner public URL | `https://scanner.hairscalptradingco.com` |
| WAHA | `https://waha.hairscalptradingco.com` |
| Spreadsheet ID | `1vRNv44R5SohaZVMiFGbGntevFS1rs9yhsiCtnHXb5hE` |

### VPS paths & services

| Item | Location / unit |
|------|------------------|
| App code | `/opt/salary-box-app/` |
| Systemd app | `salarybox-app.service` |
| WhatsApp env drop-in | `/etc/systemd/system/salarybox-app.service.d/whatsapp.conf` |
| WAHA secrets file | `/etc/salarybox/waha.env` |
| WAHA webhook watchdog | `salarybox-waha-watchdog.timer` (every ~2 min) |

### Windows (office / scanner PC)

| Item | Notes |
|------|--------|
| SSH key (gitignored) | `bridge/aiface_web_sheets/vps_tunnel_watchdog_ed25519` |
| Tunnel service | Windows service `CloudflaredTunnel` (named tunnel) |
| Bridge / watchdog bats | `run_cloudflare_tunnel_service.bat`, `run_tunnel_watchdog.bat`, etc. |
| Docs | `CLOUDFLARE_QUICK_TUNNEL_RUNBOOK.md`, `TUNNEL_WATCHDOG_SERVICE.md`, `TAILSCALE_SETUP.md` |

### Deploy pattern used in this work

1. Edit locally under `attendance-app/`
2. SCP/SFTP key files to `/opt/salary-box-app/...` via Paramiko + the Ed25519 key above
3. `systemctl restart salarybox-app`
4. Wait ~6–8s for Sheets `init_sheets` before health checks

---

## 4. Features shipped (this phase)

### A. Staff admin UX

- Search, full edit (name, phone, salary, OT, joining date, late allowance, branch, role), delete
- Staff list/detail shows salary, OT, phone, etc.
- Settings also supports salary + OT inline
- Files: `frontend/src/pages/admin/AdminStaff.jsx`, `AdminSettings.jsx`, `backend/routers/employees.py`

### B. Late policy

- **Salon:** half-day late only if **> 1 hour** late
- **Office:** default late monthly allowance **6**; seniors (Anita / Bunno / Daisy from PDF seed) **10** via phone seed
- Employee fields: `joining_date`, `late_monthly_allowance`, OT on profiles
- Files: `backend/utils/late_policy.py`, `backend/utils/seed_late_allowances.py`

### C. Manual deductions

- Sheet: `deductions`
- Admin UI under More → Deductions
- Files: `backend/routers/deductions.py`, `frontend/src/pages/admin/AdminDeductions.jsx`

### D. Employee lifecycle + notifications

- Milestones / in-app notifications
- Files: `backend/utils/lifecycle.py`, `backend/routers/lifecycle.py`, `frontend/src/pages/admin/AdminLifecycle.jsx`

### E. Leave from app → WhatsApp admins only

- Employee: History → Apply for Leave (`LeaveApply.jsx`)
- Stored in `leave_requests` as **pending**
- On create, backend DMs **admin phones only** (employees with `role=admin`, plus optional `WA_ADMIN_NUMBERS`) — **not** the group
- Message type label: **single day** / **multiple days** (not raw `single`/`multiple`)
- Files: `backend/routers/leaves.py`, `backend/utils/waha_client.py` (`notify_admins_leave_request`)

### F. WhatsApp group approvals → payroll + leave_requests

- Group: **AESTHETIQUE ATTENDENCE** (`LIVE_GROUP_ID` in env)
- Flow: group message → webhook → parse → match employee → write `wa_approvals` → map into `leave_requests` (create approved leave, or approve overlapping pending)
- `WA_MODE=PROD` on VPS
- Files:
  - `backend/routers/whatsapp.py`
  - `backend/utils/whatsapp_parse.py`, `whatsapp_match.py`
  - `backend/utils/waha_config.py`, `waha_client.py`, `waha_watchdog.py`
  - `frontend/src/pages/admin/AdminWhatsApp.jsx`
  - Sheets helpers in `backend/models/sheets.py` (`wa_approvals`, `LeaveSheet.upsert_whatsapp_approval`)

### G. Salon-only WhatsApp payroll rules

In `backend/utils/salary_calculator.py` (**Salon only**; Back Office unchanged):

| Situation | Effect |
|-----------|--------|
| WhatsApp-approved half-day | 0.5 day deduction |
| WhatsApp-approved full day off | 1 day |
| Unapproved off / short day (no WA approval) | **2-day** pay cut (`WA_UNAPPROVED_PENALTY_DAYS`, default 2) |

### H. Scanner / ADMS / mapping (earlier + continued)

- Iclock / ADMS routes, command queue, device pull, user sync
- Raw attendance mapping on VPS
- Named Cloudflare tunnel for scanner
- Files: `backend/routers/iclock.py`, `utils/scanner_*.py`, `utils/map_raw_attendance.py`, bridge scripts under `bridge/aiface_web_sheets/`

---

## 5. Google Sheets tabs (relevant)

Defined / used heavily in `backend/models/sheets.py`:

| Tab | Role |
|-----|------|
| employees | Staff master (role, branch, salary, OT, late allowance, joining_date, phone, …) |
| attendance / raw attendance | Punches + mapped days |
| leave_requests | App leave + WA-mapped approvals |
| wa_approvals | Parsed WhatsApp group approvals |
| deductions | Manual salary deductions |
| (+ payroll / holidays / settings as before) |

---

## 6. Key API surface (new / important)

| Prefix | Purpose |
|--------|---------|
| `/api/leaves` | Apply / list / approve leave; triggers admin WA DM on apply |
| `/api/whatsapp/webhook` | WAHA inbound events |
| `/api/whatsapp/*` | Admin WhatsApp tooling / status |
| `/api/deductions` | CRUD deductions |
| `/api/lifecycle` | Lifecycle milestones / notifications |
| `/api/attendance/scanner` | Bridge posts scanner punches (`SCANNER_API_KEY`) |
| `/api` + iclock routes | Device ADMS / websocket style traffic |

Router registration: `backend/main.py`.

---

## 7. WhatsApp env (example + prod)

Template: `backend/.env.example`

```
WA_MODE=TEST|PROD
WAHA_BASE_URL=https://waha.hairscalptradingco.com
WAHA_API_KEY=...
WAHA_SESSION=ahlaiteam
SENDER_NUMBER=918433838505@c.us
LIVE_GROUP_NAME=AESTHETIQUE ATTENDENCE
LIVE_GROUP_ID=919967123333-1502260964@g.us
TEST_GROUP_ID=...
TIMEZONE=Asia/Kolkata
WA_WEBHOOK_SECRET=...
WA_UNAPPROVED_PENALTY_DAYS=2
WA_ADMIN_NUMBERS=...   # optional extra admin chat IDs
```

**Prod:** `WA_MODE=PROD` via systemd drop-in + `/etc/salarybox/waha.env`.

**Verified admin DM chats (from earlier smoke test):**  
`917021247525`, `919930068840`, `919820188505` (employees with `role=admin`).

---

## 8. Important operational pitfalls

1. **Cloudflare 1010 on WAHA `sendText`** — WAHA calls from outside/VPS need a browser-like `User-Agent` (fixed in `waha_client.py`). Prefer sending from VPS.
2. **`LIVE_GROUP_NAME` has a space** — must be quoted in systemd (`Environment="LIVE_GROUP_NAME=..."`).
3. **After `systemctl restart salarybox-app`** — wait ~6–8s for Sheets init before probing APIs.
4. **Watchdog** — `salarybox-waha-watchdog.timer` re-attaches webhooks (OneInbox + Salary Box) to the WAHA session; if leave/group stop updating, check timer + session status first.
5. **Do not commit** SSH private key, `.env`, `service_account.json`, bridge `sync_log.txt` / `tunnel_log.txt` (now gitignored).
6. **PowerShell** — `&&` and `|` inside remote `grep` strings break easily; use `;` or Python Paramiko deploy scripts.

---

## 9. Frontend admin map

| Page | File |
|------|------|
| Shell / nav | `frontend/src/pages/admin/AdminApp.jsx` |
| Staff | `AdminStaff.jsx` |
| Attendance | `AdminAttendance.jsx` |
| Payroll | `AdminPayroll.jsx` |
| Settings | `AdminSettings.jsx` |
| Deductions | `AdminDeductions.jsx` |
| Lifecycle | `AdminLifecycle.jsx` |
| WhatsApp | `AdminWhatsApp.jsx` |
| Employee leave UI | `frontend/src/components/LeaveApply.jsx` |
| API helpers | `frontend/src/utils/api.js` |

---

## 10. Bridge / deploy helper scripts

Many one-off deploy/diag scripts live under `bridge/aiface_web_sheets/` (`_deploy_whatsapp.py`, `_deploy_leave_wa.py`, `_deploy_wa_salon_watchdog.py`, tunnel installers, map/diag helpers). Prefer reusing the latest `_deploy_*.py` pattern rather than inventing new SSH flows.

Core long-lived bridge code: `aiface_web_to_sheets.py`, `_tunnel_url_watchdog.py`.

---

## 11. Git status (as of handoff)

- Latest push: **`d6e5a58`** on `origin/main`
- Message: *Add WhatsApp leave approvals, deductions, lifecycle, and staff/payroll admin upgrades.*
- Intentionally **not** pushed: local bridge logs (`sync_log.txt`, `tunnel_log.txt`)

---

## 12. Suggested next checks for a new agent

1. Confirm VPS: `systemctl is-active salarybox-app salarybox-waha-watchdog.timer`
2. Confirm `WA_MODE=PROD` and webhook URL on WAHA session
3. Smoke: apply leave in app → admins receive DM with **Type: single day / multiple days**
4. Smoke: post approval in group → row in `wa_approvals` + approved `leave_requests`
5. Payroll preview for a Salon employee with unapproved absence → 2-day cut
6. Scanner: punch on device → appears via named tunnel / mapping path

---

## 13. Prior chat context

Full agent transcript for this workstream:  
`C:\Users\HP\.cursor\projects\c-Users-HP-Desktop-attendance-system-app\agent-transcripts\820cd900-cb63-49c8-bbaf-179757f3b6bd\820cd900-cb63-49c8-bbaf-179757f3b6bd.jsonl`

Cite as: [Salary Box WA handoff](820cd900-cb63-49c8-bbaf-179757f3b6bd)
