"""Deploy VPS auto-pull scanner sync + ADMS command queue on 103.204.169.245."""
from __future__ import annotations

import io
import os
import tarfile
import textwrap
from pathlib import Path

import paramiko
import requests

PASS = os.environ.get("VPS_PASS", "LghVeujq1sa7Nbm")
HOST = "103.204.169.245"
SN = "AYTD26044332"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")

FILES = [
    "backend/routers/iclock.py",
    "backend/utils/adms_command_queue.py",
    "backend/utils/scanner_device_pull.py",
    "backend/utils/map_raw_attendance.py",
    "backend/utils/raw_attendance_sheet.py",
    "backend/utils/scanner_parse.py",
    "backend/utils/scanner_user_cache.py",
]


def main() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in FILES:
            p = ROOT / rel
            arc = rel.replace("backend/", "")
            tar.add(p, arcname=arc)

    env = textwrap.dedent(
        """\
        AIFACE_IP=192.168.5.229
        AIFACE_WEB_PASSWORD=123
        AIFACE_SN=AYTD26044332
        AIFACE_PORT=80
        # Set when salon exposes device via Cloudflare tunnel / port-forward:
        # AIFACE_BASE_URL=https://your-tunnel.trycloudflare.com
        POLL_INTERVAL_SECONDS=30
        REQUEST_TIMEOUT_SECONDS=25
        MAX_PAGES_PER_CYCLE=20
        SCANNER_PULL_STATE_DB=/var/lib/salarybox/scanner_pull_state.db
        """
    )

    pull_service = textwrap.dedent(
        """\
        [Unit]
        Description=Salary Box VPS scanner HTTP pull (AiFace getlog)
        After=network-online.target salarybox-app.service
        Wants=network-online.target

        [Service]
        Type=simple
        WorkingDirectory=/opt/salary-box-app/backend
        EnvironmentFile=/opt/salary-box-app/scanner-pull.env
        ExecStart=/opt/salary-box-app/.venv/bin/python -m utils.scanner_device_pull --loop
        Restart=always
        RestartSec=10

        [Install]
        WantedBy=multi-user.target
        """
    )

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 300) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")

    sftp = c.open_sftp()
    with sftp.file("/tmp/salarybox_pull_deploy.tgz", "wb") as f:
        f.write(buf.getvalue())
    with sftp.file("/opt/salary-box-app/scanner-pull.env", "w") as f:
        f.write(env)
    with sftp.file("/tmp/salarybox-scanner-pull.service", "w") as f:
        f.write(pull_service)
    sftp.close()

    print(
        run(
            """
set -e
mkdir -p /var/lib/salarybox
tar -xzf /tmp/salarybox_pull_deploy.tgz -C /opt/salary-box-app/backend
cp /tmp/salarybox-scanner-pull.service /etc/systemd/system/salarybox-scanner-pull.service
systemctl daemon-reload
systemctl enable salarybox-scanner-pull
systemctl restart salarybox-app
sleep 10
systemctl restart salarybox-scanner-pull
sleep 5
echo '=== services ==='
systemctl is-active salarybox-app salarybox-scanner-pull salarybox-map-raw.timer
echo '=== pull probe ==='
cd /opt/salary-box-app/backend
/opt/salary-box-app/.venv/bin/python -m utils.scanner_device_pull --probe 2>&1 | head -8 || true
echo '=== pull once ==='
/opt/salary-box-app/.venv/bin/python -m utils.scanner_device_pull --once 2>&1 | tail -5 || true
echo '=== pull journal ==='
journalctl -u salarybox-scanner-pull -n 15 --no-pager
echo '=== iclock getrequest (commands appended) ==='
curl -sS -m 8 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332' | head -c 320; echo
"""
        )
    )
    c.close()

    g = requests.get(f"http://{HOST}:8002/iclock/getrequest?SN={SN}", timeout=15)
    print("public getrequest", g.status_code, len(g.text), repr(g.text[:100]))
    h = requests.get(f"http://{HOST}:8002/api/health", timeout=15)
    print("health", h.status_code, h.json().get("status"))
    print("VPS_PULL_DEPLOY_OK")


if __name__ == "__main__":
    main()
