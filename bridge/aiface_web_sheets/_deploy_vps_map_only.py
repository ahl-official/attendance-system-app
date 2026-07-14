"""Deploy VPS-side Raw→attendance mapping (endpoint + timer)."""
from __future__ import annotations

import io
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
PASS = os.environ["VPS_PASS"]
SECRET = os.environ.get("MAP_RAW_SECRET", "")

FILES = [
    "backend/routers/attendance.py",
    "backend/routers/iclock.py",
    "backend/utils/map_raw_attendance.py",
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
    with sftp.file("/tmp/vps_map.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    remote = f"""
set -e
tar -xzf /tmp/vps_map.tgz -C /opt/salary-box-app
mkdir -p /etc/systemd/system/salarybox-app.service.d
cat > /etc/systemd/system/salarybox-app.service.d/map-raw.conf <<'EOF'
[Service]
Environment=MAP_RAW_SECRET={SECRET}
EOF

cat > /etc/systemd/system/salarybox-map-raw.service <<'EOF'
[Unit]
Description=Salary Box map Raw_Attendance to monthly attendance
After=network.target salarybox-app.service
Wants=salarybox-app.service

[Service]
Type=oneshot
# Hit uvicorn :8000 directly (nginx :8002 can 502 during restarts).
# Retry briefly; fail the unit if response is not JSON with "written".
ExecStart=/bin/bash -c 'for i in 1 2 3 4 5; do out=$(curl -sS -m 180 -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8000/api/attendance/map-raw-internal); echo "$out"; echo "$out" | grep -q '"'"'"written"'"'"' && exit 0; sleep 5; done; exit 1'
EOF

cat > /etc/systemd/system/salarybox-map-raw.timer <<'EOF'
[Unit]
Description=Run Raw to attendance map every 2 minutes on VPS

[Timer]
OnBootSec=45s
OnUnitActiveSec=2min
AccuracySec=15s
Persistent=true
Unit=salarybox-map-raw.service

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl restart salarybox-app
systemctl enable --now salarybox-map-raw.timer
sleep 3
systemctl is-active salarybox-app
systemctl is-active salarybox-map-raw.timer
systemctl is-enabled salarybox-map-raw.timer
systemctl list-timers salarybox-map-raw.timer --no-pager
curl -sS -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8000/api/attendance/map-raw-internal
echo
"""
    _, o, e = c.exec_command(remote, timeout=180)
    print(o.read().decode("utf-8", "replace"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR", err[-1500:])
    c.close()
    print("deploy done")


if __name__ == "__main__":
    main()
