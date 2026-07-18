"""VPS-only scanner path on original 103.204.169.245:8002 — repair + deploy."""
from __future__ import annotations

import io
import os
import subprocess
import tarfile
from pathlib import Path

import paramiko
import requests

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
SN = "AYTD26044332"
SECRET = "sb-map-raw-7f3a9c2e1d4b"
PASS = os.environ.get("VPS_PASS", "LghVeujq1sa7Nbm")

DEPLOY_FILES = [
    "backend/routers/iclock.py",
    "backend/utils/map_raw_attendance.py",
    "backend/utils/raw_attendance_sheet.py",
    "backend/routers/attendance.py",
]


def tarball() -> bytes:
    subprocess.check_call(["npm", "run", "build"], cwd=str(ROOT / "frontend"), shell=True)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in DEPLOY_FILES:
            tar.add(ROOT / f, arcname=f)
        dist = ROOT / "frontend" / "dist"
        for p in dist.rglob("*"):
            if p.is_file():
                tar.add(p, arcname=str(p.relative_to(ROOT)).replace("\\", "/"))
    return buf.getvalue()


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    sftp = c.open_sftp()
    with sftp.file("/tmp/vps_original.tgz", "wb") as fh:
        fh.write(tarball())
    sftp.close()

    remote = f"""
set -e
tar -xzf /tmp/vps_original.tgz -C /opt/salary-box-app

mkdir -p /etc/systemd/system/salarybox-app.service.d
cat > /etc/systemd/system/salarybox-app.service.d/map-raw.conf <<'EOF'
[Service]
Environment=MAP_RAW_SECRET={SECRET}
EOF

cat > /etc/systemd/system/salarybox-map-raw.service <<'EOF'
[Unit]
Description=Salary Box map Raw_Attendance to monthly attendance
After=network.target salarybox-app.service

[Service]
Type=oneshot
ExecStart=/usr/bin/curl -sS -m 180 -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8000/api/attendance/map-raw-internal
EOF

cat > /etc/systemd/system/salarybox-map-raw.timer <<'EOF'
[Unit]
Description=Map Raw to attendance every 2 min on VPS

[Timer]
OnBootSec=45s
OnUnitActiveSec=2min
AccuracySec=15s
Unit=salarybox-map-raw.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl restart salarybox-app
systemctl enable --now salarybox-map-raw.timer
sleep 4
systemctl is-active salarybox-app
systemctl is-active salarybox-map-raw.timer

echo '=== iclock local ==='
curl -sS -m 8 'http://127.0.0.1:8002/iclock/getrequest?SN={SN}' | head -c 120; echo

echo '=== map catch-up ==='
sleep 10
curl -sS -m 180 -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8002/api/attendance/map-raw-internal
echo

echo '=== recent iclock access ==='
grep -h iclock /var/log/nginx/access.log 2>/dev/null | tail -8 || echo none
"""
    _, o, e = c.exec_command(remote, timeout=300)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    print(out.encode("ascii", "replace").decode())
    if err.strip():
        print("ERR", err.encode("ascii", "replace").decode()[-800:])
    c.close()

    for port in (8002, 8001):
        try:
            g = requests.get(
                f"http://{HOST}:{port}/iclock/getrequest?SN={SN}",
                timeout=15,
            )
            print(f"public:{port} iclock", g.status_code, repr(g.text[:60]))
        except Exception as exc:
            print(f"public:{port} iclock FAIL", exc)

    h = requests.get(f"http://{HOST}:8002/api/health", timeout=15)
    print("health", h.status_code, h.json().get("status"))


if __name__ == "__main__":
    main()
