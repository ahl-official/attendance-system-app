"""Check ADMS connectivity + last scanner settings + firewall."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"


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
    raise SystemExit("Set VPS_PASS")


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)

    cmds = [
        # last scanner events from settings via python
        r'''cd /opt/salary-box-app/backend && /opt/salary-box-app/.venv/bin/python - <<'PY'
import json, os, sys
sys.path.insert(0, ".")
from models.sheets import SettingsSheet
s = SettingsSheet.get_all()
for k in sorted(s):
    if "scan" in k.lower() or "device" in k.lower() or "raw" in k.lower() or "map" in k.lower() or "aiface" in k.lower() or "adms" in k.lower():
        v = str(s[k])
        print(k, "=", v[:300])
PY''',
        # nginx access samples for 8002 / POST
        "tail -n 50 /var/log/nginx/access.log | head -50",
        "zgrep -h 'iclock\\|cdata\\|ATTLOG' /var/log/nginx/access.log /var/log/nginx/access.log.1 2>/dev/null | tail -40 || echo none",
        "grep -E ' 8002 |:8002' /var/log/nginx/access.log | tail -20 || echo no8002",
        # firewall
        "ufw status 2>/dev/null | head -30; iptables -L INPUT -n 2>/dev/null | head -25",
        # external probe from VPS to itself via public IP
        "curl -sS -m 8 -o /tmp/ic1.txt -w 'pub8002:%{http_code}\\n' 'http://103.204.169.245:8002/iclock/getrequest?SN=AYTD26044332'; head -c 200 /tmp/ic1.txt; echo",
        "curl -sS -m 8 -o /tmp/ic2.txt -w 'pub443:%{http_code}\\n' 'https://103.204.169.245.sslip.io/iclock/getrequest?SN=AYTD26044332' -k; head -c 200 /tmp/ic2.txt; echo",
    ]
    for cmd in cmds:
        print("\n====", cmd[:100].replace("\n", " "), "====")
        _, o, e = c.exec_command(cmd, timeout=90)
        out = o.read().decode("utf-8", "replace")
        err = e.read().decode("utf-8", "replace")
        text = (out + (("\nERR\n" + err) if err.strip() else ""))[-5000:]
        print(text.encode("ascii", "replace").decode("ascii"))
    c.close()


if __name__ == "__main__":
    main()
