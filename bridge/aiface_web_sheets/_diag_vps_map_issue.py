"""Diagnose VPS scanner ingest + mapping (no secrets in output)."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import paramiko

HOST = "103.204.169.245"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    env = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("VPS_PASS="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "LghVeujq1sa7Nbm"


REMOTE_PY = r'''
import json, sqlite3, os, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")

IST = timezone(timedelta(hours=5, minutes=30))

def j(x):
    print(json.dumps(x, ensure_ascii=True, default=str))

# Settings scanner events
from models.sheets import SettingsSheet, get_spreadsheet, AttendanceSheet
s = SettingsSheet.get_all()
for k in ("last_scanner_sync", "last_scanner_device_event", "last_scanner_error"):
    v = s.get(k)
    if v:
        print(k + ":", str(v)[:500])

# Raw rows (fresh read, bypass cache)
ss = get_spreadsheet()
raw_ws = ss.worksheet("Raw_Attendance")
raw_vals = raw_ws.get_all_records()
raw_sorted = sorted(raw_vals, key=lambda r: str(r.get("Punch_Timestamp") or r.get("Synced_At") or ""))
print("raw_total", len(raw_vals))
print("raw_newest_8:")
for r in raw_sorted[-8:]:
    j({
        "rid": str(r.get("Record_ID") or "")[:20],
        "pin": r.get("Employee_ID"),
        "name": r.get("Employee_Name"),
        "ts": r.get("Punch_Timestamp"),
        "synced": r.get("Synced_At"),
        "inout": r.get("InOut"),
    })

# Mapped state DB
db_path = "/opt/salary-box-app/backend/data/raw_mapped.db"
try:
    db = sqlite3.connect(db_path)
    mapped_n = db.execute("SELECT COUNT(*) FROM mapped_records").fetchone()[0]
    print("mapped_db_count", mapped_n)
    unmapped = []
    for r in raw_sorted:
        rid = str(r.get("Record_ID") or "").strip()
        if not rid:
            continue
        hit = db.execute("SELECT 1 FROM mapped_records WHERE record_id=? LIMIT 1", (rid,)).fetchone()
        if not hit:
            unmapped.append(r)
    print("unmapped_raw", len(unmapped))
    for r in unmapped[-12:]:
        j({
            "rid": str(r.get("Record_ID") or "")[:20],
            "pin": r.get("Employee_ID"),
            "name": r.get("Employee_Name"),
            "ts": r.get("Punch_Timestamp"),
        })
except Exception as e:
    print("mapped_db_error", e)

# July attendance newest
now = datetime.now(IST)
att = AttendanceSheet.for_month(now.year, now.month)
att_sorted = sorted(att, key=lambda r: str(r.get("timestamp") or ""))
print("att_month", now.strftime("%Y-%m"), "count", len(att))
print("att_newest_8:")
for r in att_sorted[-8:]:
    j({
        "emp_id": r.get("emp_id"),
        "name": r.get("emp_name"),
        "type": r.get("punch_type"),
        "ts": r.get("timestamp"),
        "status": r.get("status"),
    })

# Try map
print("--- run_map ---")
from utils.map_raw_attendance import map_pending_raw_to_attendance
print(json.dumps(map_pending_raw_to_attendance(limit=500), ensure_ascii=True, default=str))
'''


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/diag_map_vps.py", "w") as fh:
        fh.write(REMOTE_PY)
    sftp.close()

    cmds = [
        "systemctl is-active salarybox-app salarybox-map-raw.timer",
        "journalctl -u salarybox-app --since '24 hours ago' --no-pager | grep -iE 'attlog|map_error|iclock/cdata|POST table|raw \\+|mapped \\+|error|traceback' | tail -40",
        "grep -h iclock /var/log/nginx/access.log 2>/dev/null | tail -20",
        "journalctl -u salarybox-map-raw.service --since '24 hours ago' --no-pager | tail -25",
        "cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python /tmp/diag_map_vps.py",
    ]
    for cmd in cmds:
        print("\n====", cmd[:72], "====")
        _, o, e = c.exec_command(cmd, timeout=240)
        text = (o.read() + e.read()).decode("utf-8", "replace")
        print(text.encode("ascii", "replace").decode()[-8000:])
    c.close()


if __name__ == "__main__":
    main()
