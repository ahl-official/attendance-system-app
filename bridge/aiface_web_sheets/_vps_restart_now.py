"""Restart salarybox-app and verify iclock endpoints."""
from __future__ import annotations

import os

import paramiko

HOST = "103.204.169.245"
PASS = os.environ.get("VPS_PASS", "LghVeujq1sa7Nbm")

CMDS = [
    "systemctl status salarybox-app --no-pager | head -25",
    "journalctl -u salarybox-app -n 30 --no-pager",
    "ss -lntp | grep -E ':8000|:8002|uvicorn' || true",
    "systemctl restart salarybox-app",
    "sleep 12",
    "systemctl is-active salarybox-app",
    "curl -sS -m 10 http://127.0.0.1:8000/api/health; echo",
    "curl -sS -m 10 http://127.0.0.1:8002/api/health; echo",
    "curl -sS -m 10 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332' | head -c 120; echo",
    "curl -sS -m 10 'http://127.0.0.1/iclock/getrequest?SN=AYTD26044332' | head -c 120; echo",
]


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    for cmd in CMDS:
        print("====", cmd[:72], "====")
        _, o, e = c.exec_command(cmd, timeout=120)
        print((o.read() + e.read()).decode("utf-8", "replace")[:3000])
    c.close()


if __name__ == "__main__":
    main()
