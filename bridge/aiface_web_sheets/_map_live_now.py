"""Live check: device heartbeats + raw backlog + force map."""
from __future__ import annotations

import os
import re
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
SECRET = "sb-map-raw-7f3a9c2e1d4b"


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    helper = ROOT / "bridge" / "aiface_web_sheets" / "_check_ip_and_map.py"
    m = re.search(r'return "([^"]+)"', helper.read_text(encoding="utf-8", errors="replace"))
    if m:
        return m.group(1)
    raise SystemExit("Set VPS_PASS")


SCRIPT = r'''
import json, os, sys, sqlite3
sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")
from models.sheets import SettingsSheet, get_spreadsheet, AttendanceSheet
from utils.map_raw_attendance import map_pending_raw_to_attendance

s = SettingsSheet.get_all()
print("last_scanner_sync =", s.get("last_scanner_sync", "")[:120])
print("last_scanner_device_event =", str(s.get("last_scanner_device_event", ""))[:500])
print("last_scanner_error =", str(s.get("last_scanner_error", ""))[:300])

print("MAP", json.dumps(map_pending_raw_to_attendance(limit=2000, fresh_raw=True), ensure_ascii=True))

ss = get_spreadsheet()
ws = ss.worksheet("Raw_Attendance")
rows = list(ws.get_all_records())
ordered = sorted(rows, key=lambda r: str(r.get("Punch_Timestamp") or r.get("Synced_At") or ""))
print("raw_count", len(rows))
print("raw_newest_8:")
for r in ordered[-8:]:
    print(json.dumps({
        "Employee_ID": r.get("Employee_ID"),
        "Employee_Name": r.get("Employee_Name"),
        "Punch_Timestamp": r.get("Punch_Timestamp"),
        "Synced_At": r.get("Synced_At"),
        "InOut": r.get("InOut"),
    }, ensure_ascii=True))

db = sqlite3.connect("/opt/salary-box-app/backend/data/raw_mapped.db")
unmapped = []
for r in ordered:
    rid = str(r.get("Record_ID") or "").strip()
    if not rid:
        continue
    if not db.execute("SELECT 1 FROM mapped_records WHERE record_id=? LIMIT 1", (rid,)).fetchone():
        unmapped.append(r)
print("unmapped_raw", len(unmapped))
for r in unmapped[-10:]:
    print("UNMAPPED", json.dumps({
        "Employee_ID": r.get("Employee_ID"),
        "Employee_Name": r.get("Employee_Name"),
        "Punch_Timestamp": r.get("Punch_Timestamp"),
    }, ensure_ascii=True))

att = AttendanceSheet.for_month(2026, 7)
atts = sorted(att, key=lambda r: str(r.get("timestamp") or ""))
print("att_july", len(att))
print("att_newest_8:")
for r in atts[-8:]:
    print(json.dumps({
        "emp_name": r.get("emp_name"), "punch_type": r.get("punch_type"),
        "timestamp": r.get("timestamp"), "status": r.get("status"),
    }, ensure_ascii=True))
'''


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/map_live.py", "w") as fh:
        fh.write(SCRIPT)
    sftp.close()

    cmds = [
        "systemctl is-active salarybox-app salarybox-map-raw.timer",
        # any real device traffic in last 2 hours?
        "journalctl -u salarybox-app --since '2 hours ago' --no-pager | grep -iE 'iclock|attlog|cdata|getrequest' | grep -v '127.0.0.1' | grep -v '103.204.169.245:0' | tail -40 || echo no_external_iclock",
        "grep -E 'iclock|cdata|ATTLOG|getrequest' /var/log/nginx/access.log | tail -30 || echo none",
        "cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python /tmp/map_live.py",
        f"curl -sS -m 120 -X POST -H 'X-Map-Secret: {SECRET}' http://127.0.0.1:8000/api/attendance/map-raw-internal; echo",
    ]
    for cmd in cmds:
        print("\n====", cmd[:80], "====")
        _, o, e = c.exec_command(cmd, timeout=180)
        text = (o.read() + e.read()).decode("utf-8", "replace")
        print(text.encode("ascii", "replace").decode("ascii")[-4500:])
    c.close()


if __name__ == "__main__":
    main()
