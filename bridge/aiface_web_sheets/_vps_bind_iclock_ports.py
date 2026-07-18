"""Make VPS accept scanner cloud push on both :8002 and :8001, then stop old Node stub."""
from __future__ import annotations

import os
import textwrap

import paramiko

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 120) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        out = o.read().decode("utf-8", "replace")
        err = e.read().decode("utf-8", "replace")
        return (out + ("\nERR:\n" + err if err.strip() else "")).strip()

    print("=== current nginx site ===")
    print(run("cat /etc/nginx/sites-available/salarybox-app"))

    conf = textwrap.dedent(
        """\
        # Salary Box app + AiFace cloud push
        # Device should use Server IP 103.204.169.245 and port 8002 (preferred)
        # Port 8001 also accepted so older device config still works.

        upstream salarybox_uvicorn {
            server 127.0.0.1:8000;
        }

        map $http_upgrade $connection_upgrade {
            default upgrade;
            ''      close;
        }

        server {
            listen 8002;
            listen [::]:8002;
            server_name _;

            client_max_body_size 20m;

            location / {
                proxy_pass http://salarybox_uvicorn;
                proxy_http_version 1.1;
                proxy_set_header Upgrade $http_upgrade;
                proxy_set_header Connection $connection_upgrade;
                proxy_set_header Host $host;
                proxy_set_header X-Real-IP $remote_addr;
                proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
                proxy_set_header X-Forwarded-Proto $scheme;
                proxy_read_timeout 3600s;
                proxy_send_timeout 3600s;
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

    print("=== stop old node bridge on 8001 ===")
    print(
        run(
            """
set -e
# stop whatever owns :8001 (old salarybox-bridge)
if ss -lntp | grep -q ':8001'; then
  pid=$(ss -lntp | awk '/:8001/{print}' | sed -n 's/.*pid=\\([0-9]*\\).*/\\1/p' | head -1)
  echo "killing pid $pid on 8001"
  kill "$pid" || true
  sleep 1
fi
# prevent auto-restart if under systemd/pm2
systemctl stop salarybox-bridge 2>/dev/null || true
systemctl disable salarybox-bridge 2>/dev/null || true
pm2 stop salarybox-bridge 2>/dev/null || true
pm2 delete salarybox-bridge 2>/dev/null || true
# crontab leftovers
crontab -l 2>/dev/null | grep -v salarybox-bridge | crontab - 2>/dev/null || true
# if started via nohup/node forever, kill by path
pkill -f '/opt/salarybox-bridge/server.js' || true
sleep 1
nginx -t
systemctl reload nginx
sleep 1
ss -lntp | grep -E ':8001|:8002|:8000' || true
curl -sS -m 5 'http://127.0.0.1:8001/api/health' | head -c 200; echo
curl -sS -m 5 'http://127.0.0.1:8002/api/health' | head -c 200; echo
curl -sS -m 5 'http://127.0.0.1:8001/iclock/getrequest?SN=AYTD26044332'; echo
curl -sS -m 5 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'; echo
"""
        )
    )
    c.close()
    print("done")


if __name__ == "__main__":
    main()
