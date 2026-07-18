"""Dump live nginx + fastapi websocket routes + reproduce /pub/chat 403."""
from __future__ import annotations

import os
import re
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


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username="root", password=load_pass(), timeout=25)

cmds = [
    "echo '=== ALL nginx sites-enabled ==='; ls -la /etc/nginx/sites-enabled/",
    "echo '=== salarybox-app ==='; cat /etc/nginx/sites-available/salarybox-app",
    "echo '=== https/acme configs mentioning 8002 or upgrade ==='; grep -Rn '8002\\|Upgrade\\|pub/chat\\|proxy_pass' /etc/nginx/sites-enabled/ 2>/dev/null | head -100",
    "echo '=== salarybox-https-acme ==='; sed -n '1,220p' /etc/nginx/sites-enabled/salarybox-https-acme 2>/dev/null || true",
    "echo '=== deployed iclock websocket routes ==='; grep -n 'websocket\\|WebSocket\\|pub/chat\\|middleware\\|CORSMiddleware' /opt/salary-box-app/backend/routers/iclock.py /opt/salary-box-app/backend/main.py 2>/dev/null",
    "echo '=== all websocket in deployed backend ==='; grep -Rn 'websocket\\|WebSocket\\|pub/chat' /opt/salary-box-app/backend --include='*.py' 2>/dev/null | head -50",
    "echo '=== recent pub/chat ==='; journalctl -u salarybox-app -n 30 --no-pager | grep -i pub/chat || true",
    """python3 - <<'PY'
import urllib.request
print('GET /pub/chat', urllib.request.urlopen('http://127.0.0.1:8002/pub/chat', timeout=5).status)
print('GET /iclock', urllib.request.urlopen('http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332', timeout=5).status)
PY""",
]
for cmd in cmds:
    print("\n====", cmd[:70].replace("\n", " "), "====")
    _, o, e = c.exec_command(cmd, timeout=90)
    print((o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")[-5000:])
c.close()
