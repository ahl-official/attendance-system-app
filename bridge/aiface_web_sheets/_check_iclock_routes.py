"""Inspect live iclock.py on VPS and test all ADMS entry points."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")


def load_pass() -> str:
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    env = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    # fallback used by existing bridge deploy helpers
    from pathlib import Path as _P
    for helper in (ROOT / "bridge" / "aiface_web_sheets").glob("_check_ip_and_map.py"):
        text = helper.read_text(encoding="utf-8", errors="replace")
        if 'return "' in text:
            import re
            m = re.search(r'return "([^"]+)"', text)
            if m:
                return m.group(1)
    raise SystemExit("Set VPS_PASS")


c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("103.204.169.245", username="root", password=load_pass(), timeout=25)

cmds = [
    "wc -l /opt/salary-box-app/backend/routers/iclock.py; sed -n '150,210p' /opt/salary-box-app/backend/routers/iclock.py",
    # exact getrequest bodies
    "echo '=== getrequest local ==='; curl -sS -m 5 'http://127.0.0.1:8000/iclock/getrequest?SN=AYTD26044332' | od -c | head -5; echo; curl -sS -m 5 -D- -o /tmp/gr.txt 'http://127.0.0.1:8000/iclock/getrequest?SN=AYTD26044332'; head -c 200 /tmp/gr.txt; echo",
    "echo '=== getrequest :8002 ==='; curl -sS -m 5 -D- -o /tmp/gr2.txt 'http://103.204.169.245:8002/iclock/getrequest?SN=AYTD26044332'; head -20 /tmp/gr2.txt; echo",
    "echo '=== getrequest :80 ==='; curl -sS -m 5 -D- -o /tmp/gr80.txt 'http://103.204.169.245/iclock/getrequest?SN=AYTD26044332'; head -c 300 /tmp/gr80.txt; echo",
    "echo '=== getrequest :443 ==='; curl -skS -m 5 -D- -o /tmp/gr443.txt 'https://103.204.169.245.sslip.io/iclock/getrequest?SN=AYTD26044332'; head -c 300 /tmp/gr443.txt; echo",
    # nginx sites that may catch :80
    "ls /etc/nginx/sites-enabled/; grep -n 'iclock\\|listen 80\\|server_name' /etc/nginx/sites-enabled/* | head -60",
]
for cmd in cmds:
    print("\n====", cmd[:70], "====")
    _, o, e = c.exec_command(cmd, timeout=40)
    print((o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")[-3500:])
c.close()
