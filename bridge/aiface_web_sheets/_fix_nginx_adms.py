"""Fix broken nginx patch and finish ADMS deploy."""
from __future__ import annotations

import os
import re
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
SECRET = "sb-map-raw-7f3a9c2e1d4b"

ACME_CONF = r"""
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

APP_CONF = r"""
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


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    helper = ROOT / "bridge" / "aiface_web_sheets" / "_check_ip_and_map.py"
    m = re.search(r'return "([^"]+)"', helper.read_text(encoding="utf-8", errors="replace"))
    if m:
        return m.group(1)
    raise SystemExit("Set VPS_PASS")


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/etc/nginx/sites-enabled/salarybox-https-acme", "w") as fh:
        fh.write(ACME_CONF)
    with sftp.file("/etc/nginx/sites-available/salarybox-app", "w") as fh:
        fh.write(APP_CONF)
    # re-upload critical backend files
    for rel in (
        "backend/routers/iclock.py",
        "backend/utils/adms_command_queue.py",
        "backend/utils/map_raw_attendance.py",
        "backend/utils/raw_attendance_sheet.py",
    ):
        sftp.put(str(ROOT / rel), f"/opt/salary-box-app/{rel}")
    sftp.close()

    cmd = f"""
set -e
ln -sf /etc/nginx/sites-available/salarybox-app /etc/nginx/sites-enabled/salarybox-app
nginx -t
systemctl reload nginx
systemctl restart salarybox-app
sleep 8
systemctl is-active salarybox-app
echo PROBE8002
curl -sS -m 8 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332' | head -c 280; echo
echo PROBE80
curl -sS -m 8 'http://127.0.0.1/iclock/getrequest?SN=AYTD26044332' | head -c 280; echo
echo PROBE_PUB
curl -sS -m 8 'http://103.204.169.245:8002/iclock/cdata?SN=AYTD26044332&options=all' | head -c 120; echo
echo MAP
curl -sS -m 120 -X POST -H 'X-Map-Secret: {SECRET}' http://127.0.0.1:8000/api/attendance/map-raw-internal; echo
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
systemctl restart salarybox-map-raw.timer
systemctl is-active salarybox-map-raw.timer
"""
    _, o, e = c.exec_command(cmd, timeout=180)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR", err.encode("ascii", "replace").decode("ascii")[-800:])
    c.close()


if __name__ == "__main__":
    main()
