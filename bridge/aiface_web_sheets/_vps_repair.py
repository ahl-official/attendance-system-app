"""Repair VPS after failed cutover: restore uvicorn, nginx 8001+8002, kill Node stub."""
from __future__ import annotations

import os
import textwrap
import time

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
SN = "AYTD26044332"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 180) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        return (
            o.read().decode("utf-8", "replace")
            + e.read().decode("utf-8", "replace")
        )

    print("=== before ===")
    print(run("systemctl is-active salarybox-app; ss -lntp | grep -E ':8000|:8001|:8002' || true"))
    print(run("journalctl -u salarybox-app -n 30 --no-pager"))

    conf = textwrap.dedent(
        """\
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
    with sftp.file("/etc/nginx/sites-available/salarybox-app", "w") as f:
        f.write(conf)
    sftp.close()

    script = r"""
set -x
# Stop old node bridge hard
pkill -9 -f '/opt/salarybox-bridge/server.js' || true
# Also kill any node holding 8001
fuser -k 8001/tcp || true
sleep 1

# Ensure unit exists and restarts
mkdir -p /etc/systemd/system/salarybox-app.service.d
cat > /etc/systemd/system/salarybox-app.service.d/override.conf <<'EOF'
[Service]
Restart=always
RestartSec=3
EOF
systemctl daemon-reload
systemctl enable salarybox-app
systemctl restart salarybox-app
sleep 3

# Link nginx site and reload
ln -sfn /etc/nginx/sites-available/salarybox-app /etc/nginx/sites-enabled/salarybox-app
nginx -t
systemctl reload nginx || systemctl restart nginx
sleep 2

echo '=== ACTIVE ==='
systemctl is-active salarybox-app nginx
echo '=== PORTS ==='
ss -lntp | grep -E ':8000|:8001|:8002' || true
echo '=== LOCAL CURL ==='
curl -sS -m 8 http://127.0.0.1:8000/api/health | head -c 250; echo
curl -sS -m 8 http://127.0.0.1:8001/api/health | head -c 250; echo
curl -sS -m 8 http://127.0.0.1:8002/api/health | head -c 250; echo
curl -sS -m 8 "http://127.0.0.1:8001/iclock/getrequest?SN=AYTD26044332"; echo
curl -sS -m 8 "http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332"; echo
"""
    print(run(script))
    c.close()

    time.sleep(1)
    for port in (8001, 8002):
        try:
            h = requests.get(f"http://{HOST}:{port}/api/health", timeout=20)
            print(f"public:{port} health", h.status_code, h.text[:160])
            g = requests.get(
                f"http://{HOST}:{port}/iclock/getrequest?SN={SN}", timeout=20
            )
            print(f"public:{port} iclock", g.status_code, repr(g.text[:60]))
        except Exception as exc:
            print(f"public:{port} ERROR", exc)


if __name__ == "__main__":
    main()
