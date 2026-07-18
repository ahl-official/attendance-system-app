"""Quick check: map timer + recent Raw→attendance mapping."""
from __future__ import annotations

import os
import paramiko

HOST = "103.204.169.245"
PASS = os.environ.get("VPS_PASS", "")
SECRET = os.environ.get("MAP_RAW_SECRET", "sb-map-raw-7f3a9c2e1d4b")

REMOTE = r"""
echo '=== services ==='
systemctl is-active salarybox-app
systemctl is-active salarybox-map-raw.timer
systemctl is-enabled salarybox-map-raw.timer
systemctl list-timers salarybox-map-raw.timer --no-pager
echo '=== last map runs ==='
journalctl -u salarybox-map-raw.service --since '6 hours ago' --no-pager | grep -E 'written|502|error|Starting|Finished' | tail -20
echo '=== live map once ==='
curl -sS -m 90 -X POST -H "X-Map-Secret: SECRET_HERE" http://127.0.0.1:8000/api/attendance/map-raw-internal
echo
""".replace("SECRET_HERE", SECRET)


def main() -> None:
    if not PASS:
        # try reading from common local .env if present
        env_path = r"c:\Users\HP\Desktop\attendance system app\attendance-app\bridge\aiface_web_sheets\.env"
        if os.path.exists(env_path):
            for line in open(env_path, encoding="utf-8", errors="replace"):
                line = line.strip()
                if line.startswith("VPS_PASS="):
                    os.environ["VPS_PASS"] = line.split("=", 1)[1].strip().strip('"').strip("'")
    passwd = os.environ.get("VPS_PASS") or PASS
    if not passwd:
        raise SystemExit("Set VPS_PASS env var")
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=passwd, timeout=25)
    _, o, e = c.exec_command(REMOTE, timeout=120)
    out = o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")
    err = e.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")
    print(out)
    if err.strip():
        print("STDERR:", err[-1500:])
    c.close()


if __name__ == "__main__":
    main()
