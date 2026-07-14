"""Deploy backend/main.py only and restart salarybox-app."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
LOCAL = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app\backend\main.py")
REMOTE = "/opt/salary-box-app/backend/main.py"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    sftp.put(str(LOCAL), REMOTE)
    sftp.close()
    _, o, e = c.exec_command(
        "systemctl restart salarybox-app && sleep 2 && systemctl is-active salarybox-app && curl -sS -m 8 http://127.0.0.1:8000/api/health | head -c 180",
        timeout=60,
    )
    print(o.read().decode())
    print(e.read().decode())
    c.close()


if __name__ == "__main__":
    main()
