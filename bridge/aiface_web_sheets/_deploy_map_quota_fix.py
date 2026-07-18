"""Deploy quota-safer map_raw + slow the map timer; force one map after cooldown."""
from __future__ import annotations

import io
import os
import tarfile
import time
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
SECRET = "sb-map-raw-7f3a9c2e1d4b"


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


def main() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        tar.add(
            ROOT / "backend" / "utils" / "map_raw_attendance.py",
            arcname="backend/utils/map_raw_attendance.py",
        )

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/map_fix.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    remote = f"""
set -e
tar -xzf /tmp/map_fix.tgz -C /opt/salary-box-app
cat > /etc/systemd/system/salarybox-map-raw.timer <<'EOF'
[Unit]
Description=Run Raw to attendance map every 5 minutes on VPS

[Timer]
OnBootSec=60s
OnUnitActiveSec=5min
AccuracySec=30s
Persistent=true
Unit=salarybox-map-raw.service

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl restart salarybox-map-raw.timer
systemctl restart salarybox-app
sleep 8
systemctl is-active salarybox-app salarybox-map-raw.timer
# wait for Sheets quota window
sleep 45
curl -sS -m 180 -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8000/api/attendance/map-raw-internal
echo
systemctl list-timers salarybox-map-raw.timer --no-pager | head -3
"""
    _, o, e = c.exec_command(remote, timeout=300)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR", err.encode("ascii", "replace").decode("ascii")[-800:])
    c.close()


if __name__ == "__main__":
    main()
