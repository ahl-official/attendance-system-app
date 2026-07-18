"""Diagnose /pub/chat 403 after SA-A120 websocket deploy."""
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
    "echo '=== salarybox-app nginx ==='; cat /etc/nginx/sites-available/salarybox-app",
    "echo '=== grep pub/chat nginx ==='; grep -Rn 'pub/chat\\|Upgrade\\|Connection' /etc/nginx/sites-enabled/ 2>/dev/null | head -80",
    "echo '=== recent 403/pub/chat ==='; journalctl -u salarybox-app -n 200 --no-pager | grep -iE 'pub/chat|403|websocket|rejected' | tail -40 || true",
    "echo '=== nginx access pub/chat ==='; grep -h 'pub/chat' /var/log/nginx/access.log 2>/dev/null | tail -20 || true",
    "echo '=== nginx error ==='; grep -iE 'pub/chat|403|websocket' /var/log/nginx/error.log 2>/dev/null | tail -20 || true",
    "echo '=== what listens ==='; ss -lntp | grep -E ':8000|:8002|:443|:80 ' || true",
    "echo '=== salarybox unit ==='; systemctl cat salarybox-app | head -40",
    "echo '=== find pub chat in code ==='; grep -Rn 'pub/chat' /opt/salary-box-app /opt 2>/dev/null | head -20 || true",
]
for cmd in cmds:
    print("\n====", cmd[:70], "====")
    _, o, e = c.exec_command(cmd, timeout=90)
    text = (o.read() + e.read()).decode("utf-8", "replace")
    print(text.encode("ascii", "replace").decode("ascii")[-4000:])
c.close()
