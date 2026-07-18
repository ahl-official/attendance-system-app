"""Full ADMS + mapping health check on VPS."""
from __future__ import annotations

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
    env = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no pass")


SCRIPT = r'''
import json, os, sys, sqlite3
sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")
from models.sheets import SettingsSheet, get_spreadsheet, AttendanceSheet
from utils.map_raw_attendance import map_pending_raw_to_attendance
from utils.datetime_utils import local_date_from_timestamp

s = SettingsSheet.get_all()
for k in ["last_scanner_sync","last_scanner_device_event","last_scanner_error","salon_scanner_id_map"]:
    v = str(s.get(k, ""))
    print(k, "=", v[:400])

print("MAP", json.dumps(map_pending_raw_to_attendance(limit=2000), ensure_ascii=True))

ss = get_spreadsheet()
ws = ss.worksheet("Raw_Attendance")
rows = list(ws.get_all_records())
ordered = sorted(rows, key=lambda r: str(r.get("Punch_Timestamp") or ""))
print("raw_count", len(rows))
for r in ordered[-5:]:
    print("RAW", json.dumps({
        "Employee_ID": r.get("Employee_ID"), "Employee_Name": r.get("Employee_Name"),
        "Punch_Timestamp": r.get("Punch_Timestamp"), "Synced_At": r.get("Synced_At"),
    }, ensure_ascii=True))

att = AttendanceSheet.for_month(2026, 7)
settings = SettingsSheet.get_all()
today = [r for r in att if str(r.get("timestamp","")).startswith("2026-07-16") or str(r.get("timestamp","")).startswith("2026-07-17")]
print("att_todayish", len(today))
for r in sorted(today, key=lambda x: str(x.get("timestamp")))[-10:]:
    print("ATT", json.dumps({
        "emp_name": r.get("emp_name"), "punch_type": r.get("punch_type"),
        "timestamp": r.get("timestamp"), "status": r.get("status"),
    }, ensure_ascii=True))
'''


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/adms_diag.py", "w") as fh:
        fh.write(SCRIPT)
    sftp.close()

    cmds = [
        # nginx / firewall / ports
        "ufw status | grep -E '8002|80|443'; ss -lntp | grep -E ':8002|:8000|:80|:443'",
        "sed -n '1,80p' /etc/nginx/sites-enabled/salarybox-app",
        # recent iclock hits (any)
        "grep -E 'iclock|cdata|ATTLOG|getrequest|devicecmd' /var/log/nginx/access.log | tail -40 || echo none_today",
        "zgrep -E 'iclock|cdata|ATTLOG|getrequest' /var/log/nginx/access.log.1 2>/dev/null | tail -20 || echo none_yesterday",
        # probe endpoints as device would
        "curl -sS -m 8 -w '\\nHTTP:%{http_code}\\n' 'http://127.0.0.1:8000/iclock/cdata?SN=AYTD26044332&options=all' | head -c 400; echo",
        "curl -sS -m 8 -w '\\nHTTP:%{http_code}\\n' 'http://103.204.169.245:8002/iclock/cdata?SN=AYTD26044332&options=all' | head -c 400; echo",
        "curl -sS -m 8 -w '\\nHTTP:%{http_code}\\n' 'http://127.0.0.1:8000/iclock/getrequest?SN=AYTD26044332' | head -c 80; echo",
        # simulate ATTLOG push
        "curl -sS -m 15 -w '\\nHTTP:%{http_code}\\n' -X POST "
        "'http://127.0.0.1:8000/iclock/cdata?SN=AYTD26044332&table=ATTLOG' "
        "-H 'Content-Type: text/plain' "
        "--data $'1\\t2026-07-17 12:05:00\\t1\\t0\\t0\\t0\\t0\\n' | head -c 80; echo",
        # app logs
        "journalctl -u salarybox-app --since '24 hours ago' --no-pager | grep -iE 'iclock|attlog|Raw_|map_error|error' | tail -40 || true",
        # python diag
        "cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python /tmp/adms_diag.py",
        f"curl -sS -m 120 -X POST -H 'X-Map-Secret: {SECRET}' http://127.0.0.1:8000/api/attendance/map-raw-internal; echo",
    ]
    for cmd in cmds:
        print("\n====", cmd[:85].replace("\n", " "), "====")
        _, o, e = c.exec_command(cmd, timeout=180)
        out = o.read().decode("utf-8", "replace")
        err = e.read().decode("utf-8", "replace")
        text = (out + (("\nERR\n" + err) if err.strip() else ""))[-5500:]
        print(text.encode("ascii", "replace").decode("ascii"))
    c.close()


if __name__ == "__main__":
    main()
