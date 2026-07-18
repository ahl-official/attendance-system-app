"""Disable LAN HTTP pull — VPS-only uses iclock cloud push + ADMS commands."""
from __future__ import annotations

import os

import paramiko

HOST = "103.204.169.245"
PASS = os.environ.get("VPS_PASS", "LghVeujq1sa7Nbm")


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    _, o, e = c.exec_command(
        """
systemctl stop salarybox-scanner-pull 2>/dev/null || true
systemctl disable salarybox-scanner-pull 2>/dev/null || true
systemctl is-enabled salarybox-scanner-pull 2>&1 || echo disabled
systemctl is-active salarybox-scanner-pull 2>&1 || echo inactive
systemctl is-active salarybox-app salarybox-map-raw.timer
""",
        timeout=60,
    )
    print((o.read() + e.read()).decode("utf-8", "replace"))
    c.close()


if __name__ == "__main__":
    main()
