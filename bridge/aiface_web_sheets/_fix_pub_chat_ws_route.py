"""Deploy /pub/chat WebSocket fix + verify scanner WS and iclock."""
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

HTTPS = textwrap.dedent(
    """\
    server {
        listen 80;
        listen [::]:80;
        server_name 103.204.169.245.sslip.io;

        location /.well-known/acme-challenge/ {
            root /var/www/html;
        }

        location /iclock {
            proxy_pass http://127.0.0.1:8000;
            proxy_http_version 1.1;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_read_timeout 180s;
        }

        location / {
            return 301 https://$host$request_uri;
        }
    }

    server {
        listen 443 ssl http2;
        listen [::]:443 ssl http2;
        server_name 103.204.169.245.sslip.io;

        ssl_certificate /etc/letsencrypt/live/103.204.169.245.sslip.io/fullchain.pem;
        ssl_certificate_key /etc/letsencrypt/live/103.204.169.245.sslip.io/privkey.pem;
        include /etc/letsencrypt/options-ssl-nginx.conf;
        ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;

        add_header Permissions-Policy "geolocation=(self)" always;
        client_max_body_size 20m;

        location /iclock {
            proxy_pass http://127.0.0.1:8000;
            proxy_http_version 1.1;
            proxy_set_header Host $host;
            proxy_set_header X-Real-IP $remote_addr;
            proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto $scheme;
            proxy_read_timeout 180s;
        }

        location / {
            proxy_pass http://127.0.0.1:8000;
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
    """
)


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    sftp.put(str(ROOT / "backend" / "main.py"), "/opt/salary-box-app/backend/main.py")
    with sftp.file("/etc/nginx/sites-available/salarybox-app", "w") as fh:
        fh.write(NGINX)
    with sftp.file("/etc/nginx/sites-available/salarybox-https-acme", "w") as fh:
        fh.write(HTTPS)
    sftp.close()

    cmd = r"""
set -e
ln -sf /etc/nginx/sites-available/salarybox-app /etc/nginx/sites-enabled/salarybox-app
ln -sf /etc/nginx/sites-available/salarybox-https-acme /etc/nginx/sites-enabled/salarybox-https-acme
nginx -t
systemctl reload nginx
systemctl restart salarybox-app
for i in 1 2 3 4 5 6 7 8 9 10 11 12; do
  if curl -sS -m 2 http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    break
  fi
  sleep 1
done
systemctl is-active salarybox-app
echo '=== route present ==='
grep -n 'pub/chat' /opt/salary-box-app/backend/main.py | head -5
echo '=== HTTP checks ==='
curl -sS -m 8 -o /dev/null -w 'pubchat_http:%{http_code}\n' http://127.0.0.1:8002/pub/chat
curl -sS -m 8 -o /dev/null -w 'iclock:%{http_code}\n' 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'
"""
    _, o, e = c.exec_command(cmd, timeout=120)
    print((o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    c.close()
    print("pub/chat websocket route deployed")


if __name__ == "__main__":
    main()
