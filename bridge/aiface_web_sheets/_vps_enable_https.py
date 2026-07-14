"""Enable HTTPS for Salary Box via Let's Encrypt + sslip.io (Chrome geolocation)."""
from __future__ import annotations

import os
import textwrap
import time

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
DOMAIN = f"{HOST}.sslip.io"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 420) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")

    # Keep HTTP 8001/8002 for ADMS device; add HTTPS site for the PWA
    http_conf = textwrap.dedent(
        f"""\
        upstream salarybox_uvicorn {{
            server 127.0.0.1:8000;
        }}

        server {{
            listen 8002;
            listen [::]:8002;
            server_name _;
            client_max_body_size 20m;
            location / {{
                proxy_pass http://salarybox_uvicorn;
                proxy_http_version 1.1;
                proxy_set_header Host $host;
                proxy_set_header X-Real-IP $remote_addr;
                proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
                proxy_set_header X-Forwarded-Proto $scheme;
                proxy_read_timeout 120s;
            }}
        }}

        server {{
            listen 8001;
            listen [::]:8001;
            server_name _;
            client_max_body_size 20m;
            location / {{
                proxy_pass http://salarybox_uvicorn;
                proxy_http_version 1.1;
                proxy_set_header Host $host;
                proxy_set_header X-Real-IP $remote_addr;
                proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
                proxy_set_header X-Forwarded-Proto $scheme;
                proxy_read_timeout 120s;
            }}
        }}
        """
    )

    # ACME challenge + temporary HTTP for this hostname (does not steal default_server)
    acme_conf = textwrap.dedent(
        f"""\
        server {{
            listen 80;
            listen [::]:80;
            server_name {DOMAIN};

            location /.well-known/acme-challenge/ {{
                root /var/www/certbot;
            }}

            location / {{
                return 301 https://$host$request_uri;
            }}
        }}
        """
    )

    sftp = c.open_sftp()
    with sftp.file("/etc/nginx/sites-available/salarybox-app", "w") as f:
        f.write(http_conf)
    with sftp.file("/etc/nginx/sites-available/salarybox-https-acme", "w") as f:
        f.write(acme_conf)
    sftp.close()

    print("--- prepare ---")
    print(
        run(
            f"""
set -e
mkdir -p /var/www/certbot
ln -sfn /etc/nginx/sites-available/salarybox-app /etc/nginx/sites-enabled/salarybox-app
ln -sfn /etc/nginx/sites-available/salarybox-https-acme /etc/nginx/sites-enabled/salarybox-https-acme
# Keep /iclock on call-audit :80 if present
grep -n 'location /iclock' /etc/nginx/sites-enabled/call-audit 2>/dev/null | head -3 || echo 'no iclock on call-audit'
ufw allow 80/tcp || true
ufw allow 443/tcp || true
nginx -t
systemctl reload nginx
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq certbot
certbot certonly --webroot -w /var/www/certbot -d {DOMAIN} --non-interactive --agree-tos --register-unsafely-without-email
ls /etc/letsencrypt/live/{DOMAIN}/
"""
        )
    )

    ssl_conf = textwrap.dedent(
        f"""\
        server {{
            listen 80;
            listen [::]:80;
            server_name {DOMAIN};

            location /.well-known/acme-challenge/ {{
                root /var/www/certbot;
            }}

            location / {{
                return 301 https://$host$request_uri;
            }}
        }}

        server {{
            listen 443 ssl http2;
            listen [::]:443 ssl http2;
            server_name {DOMAIN};

            ssl_certificate     /etc/letsencrypt/live/{DOMAIN}/fullchain.pem;
            ssl_certificate_key /etc/letsencrypt/live/{DOMAIN}/privkey.pem;
            include /etc/letsencrypt/options-ssl-nginx.conf;
            ssl_dhparam /etc/letsencrypt/ssl-dhparams.pem;

            client_max_body_size 20m;

            location / {{
                proxy_pass http://127.0.0.1:8000;
                proxy_http_version 1.1;
                proxy_set_header Host $host;
                proxy_set_header X-Real-IP $remote_addr;
                proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
                proxy_set_header X-Forwarded-Proto https;
                proxy_read_timeout 120s;
            }}
        }}
        """
    )

    sftp = c.open_sftp()
    with sftp.file("/etc/nginx/sites-available/salarybox-https-acme", "w") as f:
        f.write(ssl_conf)
    sftp.close()

    print("--- enable ssl ---")
    print(
        run(
            """
set -e
# ensure ssl snippets exist
[ -f /etc/letsencrypt/options-ssl-nginx.conf ] || curl -sS -o /etc/letsencrypt/options-ssl-nginx.conf https://raw.githubusercontent.com/certbot/certbot/master/certbot-nginx/certbot_nginx/_internal/tls_configs/options-ssl-nginx.conf
[ -f /etc/letsencrypt/ssl-dhparams.pem ] || openssl dhparam -out /etc/letsencrypt/ssl-dhparams.pem 2048
nginx -t
systemctl reload nginx
systemctl is-active salarybox-app nginx
"""
        )
    )
    c.close()

    time.sleep(2)
    https = f"https://{DOMAIN}"
    for url in (f"{https}/api/health", f"http://{HOST}:8002/api/health"):
        try:
            r = requests.get(url, timeout=25)
            print("OK", url, r.status_code, r.text[:70])
        except Exception as exc:
            print("FAIL", url, exc)
    print("HTTPS_URL", https)


if __name__ == "__main__":
    main()
