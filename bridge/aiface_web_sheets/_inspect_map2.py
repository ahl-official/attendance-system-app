"""Check scanner ingest path: nginx access, iclock, bridge gaps."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"


def load_pass() -> str:
    env_path = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    raise SystemExit("Set VPS_PASS")


SCRIPT = r'''
import json, os, sys
from collections import Counter
from datetime import datetime
sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")
from models.sheets import get_spreadsheet, AttendanceSheet, SettingsSheet, EmployeeSheet

ss = get_spreadsheet()
ws = ss.worksheet("Raw_Attendance")
rows = list(ws.get_all_records())
# punches by day
days = Counter()
for r in rows:
    ts = str(r.get("Punch_Timestamp") or "")[:10]
    if ts:
        days[ts] += 1
print("raw_by_day", dict(sorted(days.items())))

att = AttendanceSheet.for_month(2026, 7)
adays = Counter()
src = Counter()
for r in att:
    ts = str(r.get("timestamp") or "")
    day = ts[:10]
    if day:
        adays[day] += 1
    src[str(r.get("status") or "")] += 1
print("att_by_day", dict(sorted(adays.items())))
print("att_by_status", dict(src))

# today scanner present?
today = "2026-07-16"
today_raw = [r for r in rows if str(r.get("Punch_Timestamp") or "").startswith(today)]
today_att = [r for r in att if str(r.get("timestamp") or "").startswith(today)]
print("today_raw", len(today_raw))
for r in today_raw:
    print(" RAW", json.dumps({k: r.get(k) for k in ("Record_ID","Employee_ID","Employee_Name","Punch_Timestamp","Synced_At","InOut")}, ensure_ascii=True))
print("today_att_scanner", len([r for r in today_att if r.get("status")=="scanner"]))
for r in sorted(today_att, key=lambda x: str(x.get("timestamp"))):
    if r.get("status") == "scanner":
        print(" ATT", json.dumps({k: r.get(k) for k in ("emp_id","emp_name","punch_type","timestamp","status")}, ensure_ascii=True))

# pin map size vs employees
raw_map = SettingsSheet.get("salon_scanner_id_map", "{}")
pin_map = json.loads(raw_map or "{}")
emps = EmployeeSheet.all()
print("employees", len(emps), "pin_map", len(pin_map))
'''


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/inspect_map2.py", "w") as fh:
        fh.write(SCRIPT)
    sftp.close()

    cmds = [
        "cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python /tmp/inspect_map2.py",
        "sed -n '1,80p' /etc/nginx/sites-enabled/salarybox-app",
        "ls -lt /var/log/nginx/ 2>/dev/null | head -10",
        "grep -h iclock /var/log/nginx/access.log /var/log/nginx/access.log.* 2>/dev/null | tail -30 || "
        "grep -rh iclock /var/log/nginx/ 2>/dev/null | tail -30 || echo no_iclock_access",
        "curl -sS -m 5 'http://127.0.0.1:8000/iclock/getrequest?SN=TEST' | head -c 200; echo",
        "curl -sS -m 5 -X POST -H 'X-Map-Secret: sb-map-raw-7f3a9c2e1d4b' "
        "http://127.0.0.1:8000/api/attendance/map-raw-internal; echo",
    ]
    for cmd in cmds:
        print("\n====", cmd[:88], "====")
        _, o, e = c.exec_command(cmd, timeout=120)
        out = o.read().decode("utf-8", "replace")
        err = e.read().decode("utf-8", "replace")
        text = (out + (("\n" + err) if err.strip() else ""))[-4500:]
        print(text.encode("ascii", "replace").decode("ascii"))
    c.close()


if __name__ == "__main__":
    main()
