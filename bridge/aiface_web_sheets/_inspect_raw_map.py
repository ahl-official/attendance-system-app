"""Find python + inspect raw map state."""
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
import json, sqlite3, os, sys
sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")
from models.sheets import get_spreadsheet, AttendanceSheet, SettingsSheet
from utils.datetime_utils import now_iso

ss = get_spreadsheet()
ws = ss.worksheet("Raw_Attendance")
rows = list(ws.get_all_records())
print("raw_count", len(rows))
ordered = sorted(rows, key=lambda r: str(r.get("Punch_Timestamp") or r.get("Synced_At") or ""))
print("raw_newest_8:")
for r in ordered[-8:]:
    print(json.dumps({
        "Record_ID": r.get("Record_ID"),
        "Employee_ID": r.get("Employee_ID"),
        "Employee_Name": r.get("Employee_Name"),
        "Punch_Timestamp": r.get("Punch_Timestamp"),
        "Synced_At": r.get("Synced_At"),
        "InOut": r.get("InOut"),
        "Status": r.get("Status"),
    }, ensure_ascii=True))

db = "/opt/salary-box-app/backend/data/raw_mapped.db"
conn = sqlite3.connect(db)
n = conn.execute("SELECT COUNT(*) FROM mapped_records").fetchone()[0]
print("mapped_db_count", n)
newest = ordered[-80:]
mapped_new = 0
unmapped_new = []
for r in newest:
    rid = str(r.get("Record_ID") or "").strip()
    if not rid:
        continue
    hit = conn.execute("SELECT 1 FROM mapped_records WHERE record_id=? LIMIT 1", (rid,)).fetchone()
    if hit:
        mapped_new += 1
    else:
        unmapped_new.append({
            "Record_ID": rid,
            "Employee_ID": r.get("Employee_ID"),
            "Employee_Name": r.get("Employee_Name"),
            "Punch_Timestamp": r.get("Punch_Timestamp"),
        })
print("among_newest_80: mapped", mapped_new, "unmapped", len(unmapped_new))
for u in unmapped_new[:15]:
    print("UNMAPPED", json.dumps(u, ensure_ascii=True))

# total unmapped scan (may be slow if huge)
unmapped_total = 0
sample = []
for r in ordered:
    rid = str(r.get("Record_ID") or "").strip()
    if not rid:
        continue
    hit = conn.execute("SELECT 1 FROM mapped_records WHERE record_id=? LIMIT 1", (rid,)).fetchone()
    if not hit:
        unmapped_total += 1
        if len(sample) < 10:
            sample.append(rid)
print("unmapped_total", unmapped_total, "sample", sample)

att = AttendanceSheet.for_month(2026, 7)
print("att_2026_07_count", len(att))
atts = sorted(att, key=lambda r: str(r.get("timestamp") or ""))
print("att_newest_8:")
for r in atts[-8:]:
    print(json.dumps({
        "id": r.get("id"), "emp_id": r.get("emp_id"), "emp_name": r.get("emp_name"),
        "punch_type": r.get("punch_type"), "timestamp": r.get("timestamp"), "status": r.get("status"),
    }, ensure_ascii=True))
print("now", now_iso(SettingsSheet.get_all()))
'''


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)

    # discover python
    _, o, _ = c.exec_command(
        "systemctl cat salarybox-app.service | head -40; "
        "ls /opt/salary-box-app/backend/ | head; "
        "which python3; ls /opt/salary-box-app/.venv/bin/python 2>/dev/null; "
        "ls /opt/salary-box-app/venv/bin/python 2>/dev/null; "
        "ls /root/*/bin/python 2>/dev/null | head",
        timeout=30,
    )
    print("=== ENV ===")
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))

    sftp = c.open_sftp()
    with sftp.file("/tmp/inspect_map.py", "w") as fh:
        fh.write(SCRIPT)
    sftp.close()

    # try common pythons
    py_candidates = [
        "/opt/salary-box-app/.venv/bin/python",
        "/opt/salary-box-app/venv/bin/python",
        "python3",
    ]
    for py in py_candidates:
        cmd = f"cd /opt/salary-box-app/backend && {py} /tmp/inspect_map.py"
        _, o, e = c.exec_command(cmd, timeout=180)
        out = o.read().decode("utf-8", "replace")
        err = e.read().decode("utf-8", "replace")
        if out.strip() and "raw_count" in out:
            print("=== USED", py, "===")
            print(out.encode("ascii", "replace").decode("ascii")[-7000:])
            break
        print("try", py, "failed:", (err or out)[:300].encode("ascii", "replace").decode("ascii"))

    _, o, _ = c.exec_command(
        "journalctl -u salarybox-app --since '12 hours ago' --no-pager | "
        "grep -iE '/iclock|attlog|OPLOG|getrequest|cdata' | tail -40",
        timeout=40,
    )
    print("=== ICLOCK RECENT ===")
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")[-3000:])
    c.close()


if __name__ == "__main__":
    main()
