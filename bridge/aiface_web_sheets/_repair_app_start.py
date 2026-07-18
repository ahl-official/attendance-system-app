"""Check why salarybox-app failed to start; repair and verify ADMS."""
from __future__ import annotations

import os
import re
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

# show crash
_, o, e = c.exec_command(
    "systemctl status salarybox-app --no-pager -l | tail -40; "
    "journalctl -u salarybox-app -n 50 --no-pager",
    timeout=40,
)
print((o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")[-4500:])

# try import locally on VPS
_, o, e = c.exec_command(
    "cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python -c "
    "'from routers import iclock; from utils.map_raw_attendance import map_pending_raw_to_attendance; "
    "from utils.adms_command_queue import compose_getrequest_response; print(\"imports_ok\")' 2>&1",
    timeout=40,
)
print("IMPORT:", (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")[-2000:])

# restart with longer wait
_, o, e = c.exec_command(
    "systemctl restart salarybox-app; sleep 12; systemctl is-active salarybox-app; "
    "ss -lntp | grep 8000 || true; "
    "curl -sS -m 10 http://127.0.0.1:8000/api/health; echo; "
    "curl -sS -m 10 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332' | head -c 300; echo; "
    f"curl -sS -m 120 -X POST -H 'X-Map-Secret: {SECRET}' http://127.0.0.1:8000/api/attendance/map-raw-internal; echo",
    timeout=180,
)
print((o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")[-3500:])
c.close()
