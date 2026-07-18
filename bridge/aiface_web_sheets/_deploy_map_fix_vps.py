"""Deploy mapping fixes + ease quota pressure on VPS."""
from __future__ import annotations

import io
import os
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
PASS = os.environ.get("VPS_PASS", "LghVeujq1sa7Nbm")
SECRET = "sb-map-raw-7f3a9c2e1d4b"

FILES = [
    "backend/utils/raw_attendance_sheet.py",
    "backend/utils/map_raw_attendance.py",
    "backend/routers/iclock.py",
    "backend/routers/attendance.py",
]


def main() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in FILES:
            tar.add(ROOT / f, arcname=f)

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/map_fix.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    remote = f"""
set -e
tar -xzf /tmp/map_fix.tgz -C /opt/salary-box-app

cat > /etc/systemd/system/salarybox-map-raw.timer <<'EOF'
[Unit]
Description=Map Raw to attendance every 5 minutes on VPS

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min
AccuracySec=30s
Unit=salarybox-map-raw.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl restart salarybox-app
systemctl restart salarybox-map-raw.timer
sleep 5
systemctl is-active salarybox-app
systemctl is-active salarybox-map-raw.timer

echo '=== nginx iclock (last 30) ==='
grep -h iclock /var/log/nginx/access.log 2>/dev/null | tail -30 || echo none

echo '=== map catch-up ==='
sleep 15
curl -sS -m 180 -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8002/api/attendance/map-raw-internal
echo
"""
    _, o, e = c.exec_command(remote, timeout=300)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR", err.encode("ascii", "replace").decode()[-600:])
    c.close()
    print("deployed")


if __name__ == "__main__":
    main()
