"""VPS-only mode: disable LAN pull, deploy iclock ADMS push path."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko
import requests

HOST = "103.204.169.245"
PASS = os.environ.get("VPS_PASS", "LghVeujq1sa7Nbm")
SN = "AYTD26044332"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    for rel in (
        "backend/routers/iclock.py",
        "backend/utils/adms_command_queue.py",
    ):
        local = ROOT / rel
        remote = f"/opt/salary-box-app/{rel}"
        sftp.put(str(local), remote)
    sftp.close()

    def run(cmd: str) -> str:
        _, o, e = c.exec_command(cmd, timeout=120)
        return (o.read() + e.read()).decode("utf-8", "replace")

    print(
        run(
            """
systemctl stop salarybox-scanner-pull 2>/dev/null || true
systemctl disable salarybox-scanner-pull 2>/dev/null || true
systemctl restart salarybox-app
sleep 10
echo '=== status ==='
systemctl is-enabled salarybox-scanner-pull 2>&1 || true
systemctl is-active salarybox-scanner-pull 2>&1 || true
systemctl is-active salarybox-app salarybox-map-raw.timer
echo '=== getrequest sample ==='
curl -sS -m 8 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332' | head -c 400; echo
"""
        )
    )
    c.close()

    r = requests.get(f"http://{HOST}:8002/iclock/getrequest?SN={SN}", timeout=15)
    print("public", r.status_code, "QUERY" in r.text, repr(r.text[-120:]))
    print("VPS_ONLY_OK")


if __name__ == "__main__":
    main()
