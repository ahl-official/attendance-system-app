"""Confirm VPS :8002 forever + try bind :8001; report status."""
from __future__ import annotations

import os

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 90) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        raw = o.read().decode("utf-8", "replace") + e.read().decode("utf-8", "replace")
        return raw.encode("ascii", "replace").decode("ascii")

    print(
        run(
            r"""
systemctl is-active salarybox-app nginx
ss -lntp | grep -E ':8000|:8001|:8002' || true
pm2 list || true
ls /opt | grep salary || true
cat /etc/nginx/sites-enabled/salarybox-app | head -80
nginx -t
systemctl restart nginx
sleep 1
ss -lntp | grep -E ':8001|:8002' || true
curl -sS -m 5 http://127.0.0.1:8000/api/health | head -c 120; echo
curl -sS -m 5 http://127.0.0.1:8002/api/health | head -c 120; echo
curl -sS -m 5 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'; echo
# try local 8001
curl -sS -m 5 http://127.0.0.1:8001/api/health | head -c 120; echo
"""
        )
    )
    c.close()

    for port in (8002,):
        h = requests.get(f"http://{HOST}:{port}/api/health", timeout=15)
        print("public", port, h.status_code, h.text[:100])
        g = requests.get(
            f"http://{HOST}:{port}/iclock/getrequest?SN=AYTD26044332", timeout=15
        )
        print("iclock", port, g.status_code, repr(g.text[:30]))


if __name__ == "__main__":
    main()
