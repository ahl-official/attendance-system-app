"""Deep check: any scanner hits since Cloud Server was set."""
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
    "date; timedatectl | head -3",
    # all nginx access in last hour mentioning iclock OR from likely India salon IPs
    "awk -v d=\"$(date -d '90 minutes ago' '+%d/%b/%Y:%H:%M')\" '$4 > \"[\"d' /var/log/nginx/access.log | grep -iE 'iclock|cdata|ATTLOG|getrequest|devicecmd|registry' | tail -50 || echo none_90m",
    # any POST to :8002 recently
    "awk -v d=\"$(date -d '90 minutes ago' '+%d/%b/%Y:%H:%M')\" '$4 > \"[\"d' /var/log/nginx/access.log | grep ':8002' | tail -20 || echo no_8002_hits",
    # settings last event via python
    """cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python - <<'PY'
import json, os, sys
sys.path.insert(0,'.')
from models.sheets import SettingsSheet
s=SettingsSheet.get_all()
print('last_scanner_sync', s.get('last_scanner_sync'))
print('last_event', s.get('last_scanner_device_event'))
print('last_error', s.get('last_scanner_error'))
PY""",
    # probe public endpoints still OK
    "curl -sS -m 8 -o /tmp/gr.txt -w 'pub8002:%{http_code}\\n' 'http://103.204.169.245:8002/iclock/getrequest?SN=AYTD26044332'; head -c 200 /tmp/gr.txt; echo",
    "ss -lntp | grep -E ':8002|:80 ' || true",
]
for cmd in cmds:
    print("\n====", cmd[:70].replace("\n"," "), "====")
    _, o, e = c.exec_command(cmd, timeout=90)
    text = (o.read()+e.read()).decode("utf-8","replace")
    print(text.encode("ascii","replace").decode("ascii")[-3000:])
c.close()
