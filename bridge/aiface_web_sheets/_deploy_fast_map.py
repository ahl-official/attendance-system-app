"""Deploy faster VPS mapping + rebuild/admin poll frontend."""
from __future__ import annotations

import io
import os
import subprocess
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
PASS = os.environ["VPS_PASS"]
SECRET = os.environ.get("MAP_RAW_SECRET", "")


def main() -> None:
    subprocess.check_call(
        ["npm", "run", "build"],
        cwd=str(ROOT / "frontend"),
        shell=True,
    )

    files = [
        "backend/utils/map_raw_attendance.py",
        "backend/routers/attendance.py",
    ]
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in files:
            tar.add(ROOT / f, arcname=f)
        dist = ROOT / "frontend" / "dist"
        for p in dist.rglob("*"):
            if p.is_file():
                tar.add(p, arcname=str(p.relative_to(ROOT)).replace("\\", "/"))

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/fast_map.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    remote = f"""
set -e
tar -xzf /tmp/fast_map.tgz -C /opt/salary-box-app
cat > /etc/systemd/system/salarybox-map-raw.timer <<'EOF'
[Unit]
Description=Run Raw to attendance map every 30 seconds on VPS

[Timer]
OnBootSec=20s
OnUnitActiveSec=30s
AccuracySec=5s
Unit=salarybox-map-raw.service

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl restart salarybox-map-raw.timer
systemctl restart salarybox-app
sleep 3
systemctl is-active salarybox-app
systemctl is-active salarybox-map-raw.timer
curl -sS -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8002/api/attendance/map-raw-internal
echo
"""
    _, o, e = c.exec_command(remote, timeout=180)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    print(out.encode("ascii", "replace").decode())
    if err.strip():
        print("ERR", err.encode("ascii", "replace").decode()[-800:])
    c.close()
    print("done")


if __name__ == "__main__":
    main()
