"""Live diagnose: raw backlog, map API, bridge, quota."""
from __future__ import annotations

import json
import os
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
SECRET = "sb-map-raw-7f3a9c2e1d4b"


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    env_path = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no pass")


SCRIPT = r'''
import json, sqlite3, os, sys
sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")
from models.sheets import get_spreadsheet, AttendanceSheet
from utils.map_raw_attendance import map_pending_raw_to_attendance

ss = get_spreadsheet()
ws = ss.worksheet("Raw_Attendance")
rows = list(ws.get_all_records())
ordered = sorted(rows, key=lambda r: str(r.get("Punch_Timestamp") or r.get("Synced_At") or ""))
print("raw_count", len(rows))
print("raw_newest_6:")
for r in ordered[-6:]:
    print(json.dumps({
        "Record_ID": str(r.get("Record_ID") or "")[:16],
        "Employee_ID": r.get("Employee_ID"),
        "Employee_Name": r.get("Employee_Name"),
        "Punch_Timestamp": r.get("Punch_Timestamp"),
        "Synced_At": r.get("Synced_At"),
    }, ensure_ascii=True))

db = sqlite3.connect("/opt/salary-box-app/backend/data/raw_mapped.db")
mapped_n = db.execute("SELECT COUNT(*) FROM mapped_records").fetchone()[0]
unmapped = []
for r in ordered:
    rid = str(r.get("Record_ID") or "").strip()
    if not rid:
        continue
    if not db.execute("SELECT 1 FROM mapped_records WHERE record_id=? LIMIT 1", (rid,)).fetchone():
        unmapped.append(r)
print("mapped_db", mapped_n, "unmapped_raw", len(unmapped))
for r in unmapped[-10:]:
    print("UNMAPPED", json.dumps({
        "Record_ID": str(r.get("Record_ID") or "")[:16],
        "Employee_ID": r.get("Employee_ID"),
        "Employee_Name": r.get("Employee_Name"),
        "Punch_Timestamp": r.get("Punch_Timestamp"),
    }, ensure_ascii=True))

att = AttendanceSheet.for_month(2026, 7)
atts = sorted(att, key=lambda r: str(r.get("timestamp") or ""))
print("att_july", len(att))
print("att_newest_6:")
for r in atts[-6:]:
    print(json.dumps({
        "emp_id": r.get("emp_id"), "emp_name": r.get("emp_name"),
        "punch_type": r.get("punch_type"), "timestamp": r.get("timestamp"),
        "status": r.get("status"),
    }, ensure_ascii=True))

print("RUN_MAP")
print(json.dumps(map_pending_raw_to_attendance(limit=2000), ensure_ascii=True))
'''


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)

    sftp = c.open_sftp()
    with sftp.file("/tmp/diag_map_now.py", "w") as fh:
        fh.write(SCRIPT)
    sftp.close()

    cmds = [
        "systemctl is-active salarybox-app salarybox-map-raw.timer; "
        "journalctl -u salarybox-map-raw.service -n 15 --no-pager",
        "cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python /tmp/diag_map_now.py",
        f"curl -sS -m 120 -X POST -H 'X-Map-Secret: {SECRET}' "
        "http://127.0.0.1:8000/api/attendance/map-raw-internal; echo",
    ]
    for cmd in cmds:
        print("\n====", cmd[:70], "====")
        _, o, e = c.exec_command(cmd, timeout=240)
        out = o.read().decode("utf-8", "replace")
        err = e.read().decode("utf-8", "replace")
        text = (out + (("\nERR\n" + err) if err.strip() else ""))[-7000:]
        print(text.encode("ascii", "replace").decode("ascii"))
    c.close()


if __name__ == "__main__":
    main()
