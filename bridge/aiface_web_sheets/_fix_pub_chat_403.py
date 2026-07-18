"""Fix /pub/chat 403 caused by unconditional Nginx Connection: upgrade."""
from __future__ import annotations

import os
import re
import textwrap
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    helper = ROOT / "bridge" / "aiface_web_sheets" / "_check_ip_and_map.py"
    m = re.search(r'return "([^"]+)"', helper.read_text(encoding="utf-8", errors="replace"))
    if m:
        return m.group(1)
    raise SystemExit("Set VPS_PASS")


NGINX = textwrap.dedent(
    """\
    # Salary Box + AiFace ADMS / SA-A120 WebSocket push
    # Device Cloud Server: 103.204.169.245  Port 8002  HTTPS OFF

    upstream salarybox_uvicorn {
        server 127.0.0.1:8000;
    }

    map $http_user_agent $salarybox_is_browser {
        default 0;
        ~*Mozilla 1;
    }

    # Critical: only upgrade when the client sent Upgrade: websocket.
    # Connection "upgrade" on every request makes Starlette treat normal
    # HTTP GETs like /pub/chat as WebSocket and reject them with 403.
    map $http_upgrade $connection_upgrade {
        default upgrade;
        ''      close;
    }

    server {
        listen 8002;
        listen [::]:8002;
        server_name _;
        client_max_body_size 20m;

        location /iclock {
            proxy_pass http://salarybox_uvicorn;
            proxy_http_version 1.1;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_read_timeout 180s;
        }

        location / {
            if ($salarybox_is_browser) {
                return 301 https://103.204.169.245.sslip.io$request_uri;
            }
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
            proxy_read_timeout 180s;
        }
    }
    """
)


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/etc/nginx/sites-available/salarybox-app", "w") as fh:
        fh.write(NGINX)
    sftp.close()

    cmd = r"""
set -e
ln -sf /etc/nginx/sites-available/salarybox-app /etc/nginx/sites-enabled/salarybox-app
nginx -t
systemctl reload nginx
sleep 1
echo '=== pub/chat status (expect 200, not 403) ==='
curl -sS -m 8 -o /tmp/pubchat.txt -w 'pubchat:%{http_code}\n' 'http://127.0.0.1:8002/pub/chat'
head -c 120 /tmp/pubchat.txt; echo
echo '=== iclock still ok ==='
curl -sS -m 8 -o /tmp/ic.txt -w 'iclock:%{http_code}\n' 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'
head -c 160 /tmp/ic.txt; echo
echo '=== nginx upgrade map present ==='
grep -n 'connection_upgrade\|Connection \$connection_upgrade\|Connection "upgrade"' /etc/nginx/sites-available/salarybox-app
"""
    _, o, e = c.exec_command(cmd, timeout=60)
    print((o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    c.close()
    print("nginx 403 fix deployed")


if __name__ == "__main__":
    main()
