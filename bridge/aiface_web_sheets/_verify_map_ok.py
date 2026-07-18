"""Quick verify mapping health after fix."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    env_path = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    raise SystemExit("no pass")


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("103.204.169.245", username="root", password=load_pass(), timeout=25)
_, o, e = c.exec_command(
    "systemctl is-active salarybox-app salarybox-map-raw.timer; "
    "curl -sS -m 90 -X POST -H 'X-Map-Secret: sb-map-raw-7f3a9c2e1d4b' "
    "http://127.0.0.1:8000/api/attendance/map-raw-internal; echo; "
    "systemctl list-timers salarybox-map-raw.timer --no-pager | head -3",
    timeout=120,
)
print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
c.close()
