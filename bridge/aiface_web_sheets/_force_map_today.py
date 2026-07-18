"""Force map + show today attendance on VPS."""
from __future__ import annotations

import json
import os
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
SECRET = "sb-map-raw-7f3a9c2e1d4b"

SCRIPT = r'''
import json, os, sys
sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")
from models.sheets import AttendanceSheet, SettingsSheet, EmployeeSheet
from utils.map_raw_attendance import map_pending_raw_to_attendance
from utils.datetime_utils import local_date_from_timestamp

settings = SettingsSheet.get_all()
today = "2026-07-16"
att = AttendanceSheet.for_month(2026, 7)
today_rows = [r for r in att if local_date_from_timestamp(str(r.get("timestamp","")), settings) == today]
print("map", json.dumps(map_pending_raw_to_attendance(limit=2000), ensure_ascii=True))
print("today_scanner", len([r for r in today_rows if r.get("status")=="scanner"]))
for r in sorted(today_rows, key=lambda x: str(x.get("timestamp")))[-12:]:
    print(json.dumps({
        "emp_id": r.get("emp_id"), "emp_name": r.get("emp_name"),
        "punch_type": r.get("punch_type"), "timestamp": r.get("timestamp"),
        "status": r.get("status"),
    }, ensure_ascii=True))
'''


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    env = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.strip().startswith("VPS_PASS="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no pass")


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect("103.204.169.245", username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/today_att.py", "w") as fh:
        fh.write(SCRIPT)
    sftp.close()
    _, o, e = c.exec_command(
        "cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python /tmp/today_att.py",
        timeout=180,
    )
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    c.close()


if __name__ == "__main__":
    main()
