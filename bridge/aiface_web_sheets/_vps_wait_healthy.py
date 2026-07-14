"""Fix salarybox-app startup and wait until healthy."""
from __future__ import annotations

import os
import time

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 120) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        raw = o.read().decode("utf-8", "replace") + e.read().decode("utf-8", "replace")
        return raw.encode("ascii", "replace").decode("ascii")

    print(
        run(
            r"""
systemctl restart salarybox-app
for i in 1 2 3 4 5 6 7 8 9 10; do
  if curl -sS -m 2 http://127.0.0.1:8000/api/health >/tmp/sb_health.txt 2>/dev/null; then
    echo READY_$i
    cat /tmp/sb_health.txt | head -c 160; echo
    break
  fi
  echo WAIT_$i
  sleep 2
done
systemctl is-active salarybox-app
ss -lntp | grep 8000 || true
journalctl -u salarybox-app -n 25 --no-pager
curl -sS -m 5 http://127.0.0.1:8001/api/health | head -c 120; echo
curl -sS -m 5 http://127.0.0.1:8002/api/health | head -c 120; echo
curl -sS -m 5 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'; echo
"""
        )
    )
    c.close()
    time.sleep(1)
    for port in (8001, 8002):
        try:
            r = requests.get(f"http://{HOST}:{port}/api/health", timeout=20)
            print("pub", port, r.status_code, r.text[:100])
        except Exception as exc:
            print("pub", port, "ERR", exc)


if __name__ == "__main__":
    main()
