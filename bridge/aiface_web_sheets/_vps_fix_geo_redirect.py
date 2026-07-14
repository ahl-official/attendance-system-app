"""Redirect browser traffic on :8002 to HTTPS; allow geolocation on HTTPS."""
from __future__ import annotations

import os

import paramiko

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"

SALARYBOX_APP = r"""
upstream salarybox_uvicorn {
    server 127.0.0.1:8000;
}

# Browsers hitting plain HTTP :8002 → HTTPS (ADMS devices typically have no Mozilla UA)
map $http_user_agent $salarybox_is_browser {
    default 0;
    ~*Mozilla 1;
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
        proxy_read_timeout 120s;
    }

    location / {
        if ($salarybox_is_browser) {
            return 301 https://103.204.169.245.sslip.io$request_uri;
        }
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
""".lstrip()

HTTPS_ACME = r"""
server {
    listen 80;
    listen [::]:80;
    server_name 103.204.169.245.sslip.io;

    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }

    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl http2;
    listen [::]:443 ssl http2;
    server_name 103.204.169.245.sslip.io;

    ssl_certificate     /etc/letsencrypt/live/103.204.169.245.sslip.io/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/103.204.169.245.sslip.io/privkey.pem;
    include /etc/letsencrypt/options-ssl-nginx.conf;
    ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;

    client_max_body_size 20m;
    add_header Permissions-Policy "geolocation=(self)" always;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
        proxy_read_timeout 120s;
    }
}
""".lstrip()


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/etc/nginx/sites-available/salarybox-app", "w") as f:
        f.write(SALARYBOX_APP)
    with sftp.file("/etc/nginx/sites-available/salarybox-https-acme", "w") as f:
        f.write(HTTPS_ACME)
    sftp.close()
    _, o, e = c.exec_command("nginx -t && systemctl reload nginx && echo OK", timeout=30)
    print(o.read().decode())
    print(e.read().decode())
    c.close()


if __name__ == "__main__":
    main()
