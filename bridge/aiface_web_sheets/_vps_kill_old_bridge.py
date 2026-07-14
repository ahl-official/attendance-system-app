"""Find and permanently disable whatever respawns /opt/salarybox-bridge on :8001."""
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
        return o.read().decode("utf-8", "replace") + e.read().decode("utf-8", "replace")

    def show(label: str, text: str) -> None:
        safe = text.encode("ascii", "replace").decode("ascii")
        print(label)
        print(safe)

    show(
        "=== find restarters ===",
        run(
            r"""
echo '--- systemd ---'
systemctl list-units --type=service --all --no-pager | grep -iE 'salary|bridge|aiface|iclock|node' || true
ls /etc/systemd/system | grep -iE 'salary|bridge|aiface' || true
echo '--- pm2 ---'
command -v pm2 >/dev/null && pm2 list || echo no-pm2
echo '--- crontab ---'
crontab -l 2>/dev/null || true
ls /etc/cron.* 2>/dev/null
grep -R salarybox-bridge /etc/cron* /var/spool/cron 2>/dev/null || true
echo '--- parent of node ---'
ps -ef | grep -E 'salarybox-bridge|server.js' | grep -v grep || true
ss -lntp | grep 8001 || true
echo '--- docker ---'
docker ps --format '{{.Names}} {{.Ports}}' 2>/dev/null || true
"""
        )
    )

    show(
        "=== disable + free 8001 + reload nginx ===",
        run(
            r"""
set -e
# Disable any matching units
for u in salarybox-bridge salarybox-bridge.service aiface-bridge node-bridge; do
  systemctl stop "$u" 2>/dev/null || true
  systemctl disable "$u" 2>/dev/null || true
  systemctl mask "$u" 2>/dev/null || true
done

# Rename the old bridge so accidental restarts fail
if [ -d /opt/salarybox-bridge ]; then
  mv /opt/salarybox-bridge /opt/salarybox-bridge.DISABLED.$(date +%s) || true
fi

# Kill listeners on 8001
fuser -k 8001/tcp || true
pkill -9 -f 'salarybox-bridge' || true
sleep 2

# Ensure nginx config has 8001+8002
nginx -t
systemctl reload nginx
systemctl restart salarybox-app
sleep 3

echo '=== PORTS AFTER ==='
ss -lntp | grep -E ':8000|:8001|:8002' || true
echo '=== CURL ==='
curl -sS -m 8 http://127.0.0.1:8000/api/health | head -c 200; echo
curl -sS -m 8 http://127.0.0.1:8001/api/health | head -c 200; echo
curl -sS -m 8 http://127.0.0.1:8002/api/health | head -c 200; echo
curl -sS -m 8 'http://127.0.0.1:8001/iclock/getrequest?SN=AYTD26044332'; echo
curl -sS -m 8 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'; echo
"""
        )
    )
    c.close()

    time.sleep(2)
    for port in (8001, 8002):
        h = requests.get(f"http://{HOST}:{port}/api/health", timeout=20)
        print(f"public:{port}", h.status_code, h.text[:100])
        g = requests.get(
            f"http://{HOST}:{port}/iclock/getrequest?SN=AYTD26044332", timeout=20
        )
        print(f"iclock:{port}", g.status_code, repr(g.text[:40]))


if __name__ == "__main__":
    main()
