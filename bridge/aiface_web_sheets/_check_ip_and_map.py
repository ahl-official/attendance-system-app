"""Check scanner IP from VPS logs + map pending raw on VPS."""
from __future__ import annotations

import json
import os
from pathlib import Path

import paramiko

HOST = "103.204.169.245"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
SECRET = "sb-map-raw-7f3a9c2e1d4b"


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    env = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("VPS_PASS="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "LghVeujq1sa7Nbm"


REMOTE = r'''
import json, sqlite3, os, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")

IST = timezone(timedelta(hours=5, minutes=30))

from models.sheets import SettingsSheet, get_spreadsheet, AttendanceSheet
from utils.map_raw_attendance import map_pending_raw_to_attendance

# Settings / last events
s = SettingsSheet.get_all()
for k in ("last_scanner_sync", "last_scanner_device_event", "last_scanner_error"):
    v = s.get(k)
    if v:
        print(k + ":", str(v)[:600])

ss = get_spreadsheet()
raw_ws = ss.worksheet("Raw_Attendance")
raw_vals = list(raw_ws.get_all_records())
raw_sorted = sorted(raw_vals, key=lambda r: str(r.get("Punch_Timestamp") or r.get("Synced_At") or ""))
print("raw_total", len(raw_vals))
print("raw_newest_10:")
for r in raw_sorted[-10:]:
    print(json.dumps({
        "rid": str(r.get("Record_ID") or "")[:20],
        "pin": r.get("Employee_ID"),
        "name": r.get("Employee_Name"),
        "ts": r.get("Punch_Timestamp"),
        "synced": r.get("Synced_At"),
        "inout": r.get("InOut"),
    }, ensure_ascii=True))

db = sqlite3.connect("/opt/salary-box-app/backend/data/raw_mapped.db")
mapped_n = db.execute("SELECT COUNT(*) FROM mapped_records").fetchone()[0]
unmapped = []
for r in raw_sorted:
    rid = str(r.get("Record_ID") or "").strip()
    if not rid:
        continue
    if not db.execute("SELECT 1 FROM mapped_records WHERE record_id=? LIMIT 1", (rid,)).fetchone():
        unmapped.append(r)
print("mapped_db", mapped_n, "unmapped_raw", len(unmapped))
for r in unmapped[-15:]:
    print("UNMAPPED", json.dumps({
        "pin": r.get("Employee_ID"), "name": r.get("Employee_Name"),
        "ts": r.get("Punch_Timestamp"),
    }, ensure_ascii=True))

now = datetime.now(IST)
att = AttendanceSheet.for_month(now.year, now.month)
att_sorted = sorted(att, key=lambda r: str(r.get("timestamp") or ""))
print("att", now.strftime("%Y-%m"), "count", len(att))
print("att_newest_8:")
for r in att_sorted[-8:]:
    print(json.dumps({
        "emp_id": r.get("emp_id"), "name": r.get("emp_name"),
        "type": r.get("punch_type"), "ts": r.get("timestamp"), "status": r.get("status"),
    }, ensure_ascii=True))

print("RUN_MAP")
print(json.dumps(map_pending_raw_to_attendance(limit=500, fresh_raw=True), ensure_ascii=True, default=str))
'''


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)

    sftp = c.open_sftp()
    with sftp.file("/tmp/check_map.py", "w") as fh:
        fh.write(REMOTE)
    sftp.close()

    cmds = [
        # Scanner source IPs hitting iclock (last 2 hours)
        "grep -h iclock /var/log/nginx/access.log 2>/dev/null | tail -60",
        # Recent app iclock/attlog
        "journalctl -u salarybox-app --since '3 hours ago' --no-pager | grep -iE 'iclock|cdata|attlog|POST table|raw \\+|mapped \\+|map_error' | tail -30",
        "systemctl is-active salarybox-app salarybox-map-raw.timer",
        f"curl -sS -m 120 -X POST -H 'X-Map-Secret: {SECRET}' http://127.0.0.1:8002/api/attendance/map-raw-internal",
        "cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python /tmp/check_map.py",
    ]
    for cmd in cmds:
        print("\n====", cmd[:72], "====")
        _, o, e = c.exec_command(cmd, timeout=240)
        text = (o.read() + e.read()).decode("utf-8", "replace")
        print(text.encode("ascii", "replace").decode()[-9000:])
    c.close()


if __name__ == "__main__":
    main()
