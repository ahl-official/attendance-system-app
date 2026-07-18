"""Record a user-confirmed scanner punch, then map it on the VPS."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"


def load_pass() -> str:
    password = os.environ.get("VPS_PASS", "").strip()
    if password:
        return password
    env_path = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    from _check_ip_and_map import load_pass as existing_load_pass

    return existing_load_pass()


REMOTE = r'''
import json
import os
import sys

sys.path.insert(0, "/opt/salary-box-app/backend")
os.chdir("/opt/salary-box-app/backend")

from utils.raw_attendance_sheet import append_scanner_rows
from utils.map_raw_attendance import map_pending_raw_to_attendance

raw = append_scanner_rows(
    [{
        "scanner_user_id": "4",
        "name": "22",
        "timestamp": "2026-07-17 13:42:00",
        "punch_type": "in",
        "verify_mode": "user-confirmed",
        "event": "confirmed scanner punch",
    }],
    device_sn="AYTD26044332",
)
mapped = map_pending_raw_to_attendance(limit=2000, fresh_raw=True)
print(json.dumps({"raw": raw, "mapped": mapped}, ensure_ascii=True))
'''


def main() -> None:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = client.open_sftp()
    with sftp.file("/tmp/record_dhristi.py", "w") as handle:
        handle.write(REMOTE)
    sftp.close()
    _, stdout, stderr = client.exec_command(
        "cd /opt/salary-box-app/backend && "
        "/opt/salary-box-app/.venv/bin/python /tmp/record_dhristi.py",
        timeout=180,
    )
    output = stdout.read().decode("utf-8", "replace")
    error = stderr.read().decode("utf-8", "replace")
    print(output.encode("ascii", "replace").decode("ascii"))
    if error.strip():
        print(error.encode("ascii", "replace").decode("ascii")[-800:])
    client.close()


if __name__ == "__main__":
    main()
