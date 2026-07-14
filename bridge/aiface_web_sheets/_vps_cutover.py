"""Full VPS cutover: deploy app files, bind iclock on 8001+8002, keep systemd forever."""
from __future__ import annotations

import io
import os
import tarfile
import textwrap
import time
from pathlib import Path

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
REMOTE = "/opt/salary-box-app"
SN = "AYTD26044332"

FILES = [
    "backend/routers/iclock.py",
    "backend/utils/raw_attendance_sheet.py",
    "backend/utils/scanner_parse.py",
    "backend/utils/scanner_user_cache.py",
    "backend/utils/scanner_auto_map.py",
    "backend/main.py",
]


def ssh() -> paramiko.SSHClient:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    return c


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 180) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    return (out + ("\n" + err if err.strip() else "")).strip()


def deploy_files(c: paramiko.SSHClient) -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in FILES:
            p = ROOT / f
            if p.exists():
                tar.add(p, arcname=f)
    data = buf.getvalue()
    sftp = c.open_sftp()
    with sftp.file("/tmp/salarybox_cutover.tgz", "wb") as fh:
        fh.write(data)
    sftp.close()
    print(run(c, f"""
set -e
tar -xzf /tmp/salarybox_cutover.tgz -C {REMOTE}
systemctl restart salarybox-app
sleep 2
systemctl is-active salarybox-app
"""))


def bind_ports(c: paramiko.SSHClient) -> None:
    conf = textwrap.dedent(
        """\
        # Salary Box + AiFace cloud push (runs forever via systemd + nginx)
        upstream salarybox_uvicorn {
            server 127.0.0.1:8000;
        }

        server {
            listen 8002;
            listen [::]:8002;
            server_name _;
            client_max_body_size 20m;
            location / {
                proxy_pass http://salarybox_uvicorn;
                proxy_http_version 1.1;
                proxy_set_header Host $host;
                proxy_set_header X-Real-IP $remote_addr;
                proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
                proxy_set_header X-Forwarded-Proto $scheme;
                proxy_read_timeout 120s;
            }
        }

        server {
            listen 8001;
            listen [::]:8001;
            server_name _;
            client_max_body_size 20m;
            location / {
                proxy_pass http://salarybox_uvicorn;
                proxy_http_version 1.1;
                proxy_set_header Host $host;
                proxy_set_header X-Real-IP $remote_addr;
                proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
                proxy_set_header X-Forwarded-Proto $scheme;
                proxy_read_timeout 120s;
            }
        }
        """
    )
    sftp = c.open_sftp()
    with sftp.file("/etc/nginx/sites-available/salarybox-app", "w") as fh:
        fh.write(conf)
    # ensure enabled
    run(c, "ln -sfn /etc/nginx/sites-available/salarybox-app /etc/nginx/sites-enabled/salarybox-app")
    sftp.close()

    print(run(c, """
set -e
# Kill old Node stub that only returned OK and blocked real iclock
pkill -f '/opt/salarybox-bridge/server.js' || true
systemctl stop salarybox-bridge 2>/dev/null || true
systemctl disable salarybox-bridge 2>/dev/null || true
pm2 stop all 2>/dev/null || true
sleep 1
# Ensure salarybox-app always restarts
mkdir -p /etc/systemd/system/salarybox-app.service.d
cat > /etc/systemd/system/salarybox-app.service.d/override.conf <<'EOF'
[Service]
Restart=always
RestartSec=3
EOF
systemctl daemon-reload
systemctl enable salarybox-app
systemctl restart salarybox-app
nginx -t
systemctl reload nginx
sleep 2
echo '=== ports ==='
ss -lntp | grep -E ':8000|:8001|:8002' || true
echo '=== active ==='
systemctl is-active salarybox-app nginx
"""))


def verify_remote(c: paramiko.SSHClient) -> None:
    print(run(c, """
curl -sS -m 8 http://127.0.0.1:8000/api/health | head -c 220; echo
curl -sS -m 8 http://127.0.0.1:8001/api/health | head -c 220; echo
curl -sS -m 8 http://127.0.0.1:8002/api/health | head -c 220; echo
curl -sS -m 8 'http://127.0.0.1:8001/iclock/getrequest?SN=AYTD26044332'; echo
curl -sS -m 8 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'; echo
curl -sS -m 8 'http://127.0.0.1:8002/iclock/cdata?SN=AYTD26044332&options=all' | head -c 180; echo
"""))


def verify_public() -> None:
    for port in (8001, 8002):
        h = requests.get(f"http://{HOST}:{port}/api/health", timeout=20)
        print(f"public :{port} health", h.status_code, h.text[:120])
        g = requests.get(f"http://{HOST}:{port}/iclock/getrequest?SN={SN}", timeout=20)
        print(f"public :{port} getrequest", g.status_code, repr(g.text[:40]))


def main() -> None:
    c = ssh()
    try:
        print("=== deploy files ===")
        deploy_files(c)
        print("=== bind ports + forever systemd ===")
        bind_ports(c)
        print("=== remote verify ===")
        verify_remote(c)
    finally:
        c.close()
    time.sleep(1)
    print("=== public verify ===")
    verify_public()
    print("CUTOVER_OK")


if __name__ == "__main__":
    main()
