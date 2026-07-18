"""Ensure app is up; verify ADMS endpoints; force map."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
SECRET = "sb-map-raw-7f3a9c2e1d4b"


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

_, o, _ = c.exec_command("systemctl is-active salarybox-app; ss -lntp | grep 8000 || echo NO8000", timeout=20)
print("BEFORE:", o.read().decode())

_, o, _ = c.exec_command("systemctl restart salarybox-app", timeout=30)
o.channel.recv_exit_status()
time.sleep(15)

_, o, e = c.exec_command(
    """
systemctl is-active salarybox-app
ss -lntp | grep -E '8000|8002' || true
curl -sS -m 15 http://127.0.0.1:8000/api/health; echo
echo '---getrequest---'
curl -sS -m 10 'http://127.0.0.1:8000/iclock/getrequest?SN=AYTD26044332' | head -c 350; echo
echo '---pub8002---'
curl -sS -m 10 'http://103.204.169.245:8002/iclock/getrequest?SN=AYTD26044332' | head -c 350; echo
echo '---pub80---'
curl -sS -m 10 'http://103.204.169.245/iclock/getrequest?SN=AYTD26044332' | head -c 350; echo
echo '---map---'
"""
    + f"curl -sS -m 120 -X POST -H 'X-Map-Secret: {SECRET}' http://127.0.0.1:8000/api/attendance/map-raw-internal; echo\n"
    + """
journalctl -u salarybox-app -n 15 --no-pager | tail -15
""",
    timeout=180,
)
print((o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")[-5000:])
c.close()
