"""Expose /iclock on :80 as well (some AiFace ignore SerPortNo), improve getrequest."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 120) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")

    # Upload improved iclock.py
    local = ROOT / "backend" / "routers" / "iclock.py"
    sftp = c.open_sftp()
    sftp.put(str(local), "/opt/salary-box-app/backend/routers/iclock.py")

    # Discover default site on :80 and inject /iclock location if missing
    print(
        run(
            r"""
set -e
# Find which nginx conf listens on 80
conf=$(grep -Rsl 'listen 80' /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null | head -1)
echo "CONF80=$conf"
if [ -n "$conf" ] && ! grep -q 'location /iclock' "$conf"; then
  # Insert iclock location before the last closing brace of first server block is hard;
  # instead drop a dedicated snippet included from http context if possible.
  cat > /etc/nginx/conf.d/salarybox-iclock80.conf <<'EOF'
# AiFace ADMS often falls back to port 80. Proxy /iclock to Salary Box.
server {
    listen 80 default_server;
    listen [::]:80 default_server;
    server_name _;

    location /iclock/ {
        proxy_pass http://127.0.0.1:8000/iclock/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
        client_max_body_size 20m;
    }
}
EOF
  # If another default_server already owns :80, the above will fail nginx -t.
  # In that case, inject location into the existing server.
  if ! nginx -t 2>/tmp/nginx_t.err; then
    rm -f /etc/nginx/conf.d/salarybox-iclock80.conf
    echo 'default_server conflict; injecting into existing 80 conf'
    # backup
    cp "$conf" "$conf.bak.iclock"
    # Insert location block after first server { line
    python3 - <<PY
from pathlib import Path
p = Path("$conf")
text = p.read_text()
snippet = '''
    # Salary Box AiFace ADMS (added)
    location /iclock/ {
        proxy_pass http://127.0.0.1:8000/iclock/;
        proxy_http_version 1.1;
        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_read_timeout 120s;
        client_max_body_size 20m;
    }
'''
if 'location /iclock' in text:
    print('already present')
else:
    # insert after first "server {" 
    idx = text.find('server {')
    if idx < 0:
        raise SystemExit('no server block')
    brace = text.find('{', idx)
    text = text[:brace+1] + snippet + text[brace+1:]
    p.write_text(text)
    print('injected')
PY
  fi
fi

nginx -t
systemctl reload nginx
systemctl restart salarybox-app
sleep 8
curl -sS -m 5 http://127.0.0.1:8000/iclock/getrequest?SN=AYTD26044332; echo
curl -sS -m 5 http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332; echo
curl -sS -m 5 http://127.0.0.1/iclock/getrequest?SN=AYTD26044332; echo
"""
        )
    )
    sftp.close()
    c.close()

    time.sleep(1)
    for port, path in [(8002, "/iclock/getrequest"), (80, "/iclock/getrequest")]:
        try:
            r = requests.get(
                f"http://{HOST}:{port}{path}?SN=AYTD26044332", timeout=15
            )
            print(f"public :{port}", r.status_code, repr(r.text[:80]))
        except Exception as exc:
            print(f"public :{port}", type(exc).__name__, exc)


if __name__ == "__main__":
    main()
