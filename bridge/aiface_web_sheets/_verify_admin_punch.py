import os
import time
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")


def load_pass() -> str:
    env_path = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    raise SystemExit("no pass")


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("103.204.169.245", username="root", password=load_pass(), timeout=25)
time.sleep(3)
_, o, e = c.exec_command(
    "systemctl is-active salarybox-app; "
    "curl -sS -m 15 http://127.0.0.1:8000/api/health; echo; "
    "journalctl -u salarybox-app -n 40 --no-pager | tail -40",
    timeout=45,
)
print(o.read().decode("utf-8", "replace")[-3500:])
err = e.read().decode("utf-8", "replace")
if err.strip():
    print("ERR", err[-500:])
c.close()
