"""Deploy ADMS direct-to-VPS path: nginx /iclock on 80+8002, latest iclock+map."""
from __future__ import annotations

import io
import os
import re
import tarfile
import textwrap
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
SECRET = "sb-map-raw-7f3a9c2e1d4b"

FILES = [
    "backend/routers/iclock.py",
    "backend/utils/adms_command_queue.py",
    "backend/utils/map_raw_attendance.py",
    "backend/utils/raw_attendance_sheet.py",
    "backend/models/sheets.py",
]


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    env = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    helper = ROOT / "bridge" / "aiface_web_sheets" / "_check_ip_and_map.py"
    m = re.search(r'return "([^"]+)"', helper.read_text(encoding="utf-8", errors="replace"))
    if m:
        return m.group(1)
    raise SystemExit("Set VPS_PASS")


NGINX = textwrap.dedent(
    """\
    # Salary Box + AiFace ADMS cloud push (device → VPS → Sheets)
    # Device Cloud Server: 103.204.169.245  Port 8002 (or 80)  HTTPS OFF

    upstream salarybox_uvicorn {
        server 127.0.0.1:8000;
    }

    map $http_user_agent $salarybox_is_browser {
        default 0;
        ~*Mozilla 1;
    }

    # Only force Connection: upgrade when the client asked for a WebSocket.
    # Unconditional "upgrade" makes Starlette treat normal GETs (e.g. /pub/chat) as
    # WebSocket upgrades and reject them with 403.
    map $http_upgrade $connection_upgrade {
        default upgrade;
        ''      close;
    }

    # Preferred ADMS / SA-A120 port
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

    # Legacy ADMS port some firmwares use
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

# Snippet injected into default HTTP :80 server for devices that use port 80
ICLOCK80 = textwrap.dedent(
    """\
    # --- salarybox ADMS on :80 ---
    location /iclock {
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 180s;
    }
    # --- end salarybox ADMS ---
    """
)


def main() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in FILES:
            tar.add(ROOT / rel, arcname=rel)

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/adms_direct.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    with sftp.file("/etc/nginx/sites-available/salarybox-app", "w") as fh:
        fh.write(NGINX)
    sftp.close()

    remote = f"""
set -e
tar -xzf /tmp/adms_direct.tgz -C /opt/salary-box-app

# Ensure /iclock on port 80 (devices often default to 80)
# Prefer salarybox-https-acme http server or call-audit if present
if [ -f /etc/nginx/sites-enabled/call-audit ]; then
  if ! grep -q 'location /iclock' /etc/nginx/sites-enabled/call-audit; then
    # insert before first location /
    python3 - <<'PY'
from pathlib import Path
p = Path('/etc/nginx/sites-enabled/call-audit')
t = p.read_text()
snip = '''    location /iclock {{
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 180s;
    }}
'''
if 'location /iclock' not in t:
    t = t.replace('location / {{', snip + '\\n    location / {{', 1)
    p.write_text(t)
    print('patched call-audit')
else:
    print('call-audit already has iclock')
PY
  else
    echo 'call-audit already has iclock'
  fi
fi

# Also patch sslip HTTP redirect server if needed
for f in /etc/nginx/sites-enabled/salarybox-https-acme /etc/nginx/sites-enabled/default; do
  [ -f "$f" ] || continue
  if grep -q 'listen 80' "$f" && ! grep -q 'location /iclock' "$f"; then
    python3 - <<PY
from pathlib import Path
p = Path("$f")
t = p.read_text()
snip = '''    location /iclock {{
        proxy_pass http://127.0.0.1:8000;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 180s;
    }}
'''
# only patch the listen-80 server block: insert before first location in file if listen 80 exists
if 'location /iclock' not in t and 'listen 80' in t:
    # naive: insert before first "location /"
    if 'location /' in t:
        t = t.replace('location /', snip + '\\n    location /', 1)
        p.write_text(t)
        print('patched', p)
PY
  fi
done

nginx -t
systemctl reload nginx
systemctl restart salarybox-app
sleep 8
systemctl is-active salarybox-app

echo '=== endpoints ==='
curl -sS -m 8 -o /tmp/a.txt -w '8002_getrequest:%{{http_code}}\\n' 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'
head -c 220 /tmp/a.txt; echo
curl -sS -m 8 -o /tmp/b.txt -w '80_getrequest:%{{http_code}}\\n' 'http://127.0.0.1/iclock/getrequest?SN=AYTD26044332'
head -c 220 /tmp/b.txt; echo
curl -sS -m 8 -o /tmp/c.txt -w '8002_options:%{{http_code}}\\n' 'http://127.0.0.1:8002/iclock/cdata?SN=AYTD26044332&options=all'
head -c 120 /tmp/c.txt; echo

# force map
curl -sS -m 180 -X POST -H 'X-Map-Secret: {SECRET}' http://127.0.0.1:8000/api/attendance/map-raw-internal; echo

# map timer every 2 min again for catch-up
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
    _, o, e = c.exec_command(remote, timeout=240)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR", err.encode("ascii", "replace").decode("ascii")[-800:])
    c.close()
    print("ADMS direct deploy done")


if __name__ == "__main__":
    main()
