"""Stop PM2 salarybox-bridge forever; nginx owns 8001+8002 -> Salary Box."""
from __future__ import annotations

import os
import textwrap
import time

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 180) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        raw = o.read().decode("utf-8", "replace") + e.read().decode("utf-8", "replace")
        return raw.encode("ascii", "replace").decode("ascii")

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

    print(
        run(
            r"""
pm2 stop salarybox-bridge || true
pm2 delete salarybox-bridge || true
pm2 save || true
# prevent resurrect
pm2 unstartup || true
# if ecosystem still starts it, wipe dump
rm -f /root/.pm2/dump.pm2 || true
pkill -9 -f salarybox-bridge || true
fuser -k 8001/tcp || true
sleep 2

# keep folder renamed so accidental starts fail
if [ -d /opt/salarybox-bridge ]; then
  mv /opt/salarybox-bridge /opt/salarybox-bridge.DISABLED.$(date +%s)
fi

ln -sfn /etc/nginx/sites-available/salarybox-app /etc/nginx/sites-enabled/salarybox-app
nginx -t
systemctl reload nginx
systemctl restart salarybox-app
sleep 3

echo PORTS
ss -lntp | grep -E ':8000|:8001|:8002' || true
echo PM2
pm2 list || true
echo CURL8000
curl -sS -m 8 http://127.0.0.1:8000/api/health | head -c 180; echo
echo CURL8001
curl -sS -m 8 http://127.0.0.1:8001/api/health | head -c 180; echo
echo CURL8002
curl -sS -m 8 http://127.0.0.1:8002/api/health | head -c 180; echo
echo ICLOCK8001
curl -sS -m 8 'http://127.0.0.1:8001/iclock/getrequest?SN=AYTD26044332'; echo
echo ICLOCK8002
curl -sS -m 8 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'; echo
"""
        )
    )
    c.close()

    time.sleep(2)
    for port in (8001, 8002):
        try:
            h = requests.get(f"http://{HOST}:{port}/api/health", timeout=20)
            print(f"public:{port} health", h.status_code, h.text[:120])
            g = requests.get(
                f"http://{HOST}:{port}/iclock/getrequest?SN=AYTD26044332",
                timeout=20,
            )
            print(f"public:{port} iclock", g.status_code, repr(g.text[:40]))
        except Exception as exc:
            print(f"public:{port} ERROR", type(exc).__name__, exc)


if __name__ == "__main__":
    main()
