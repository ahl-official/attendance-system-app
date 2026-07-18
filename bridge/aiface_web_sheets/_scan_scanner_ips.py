"""Find scanner source IPs from nginx iclock logs on VPS."""
from __future__ import annotations

import os

import paramiko

HOST = "103.204.169.245"
PASS = os.environ.get("VPS_PASS", "LghVeujq1sa7Nbm")

CMDS = [
    "echo '=== iclock POST cdata (all time tail) ==='",
    "grep -h 'POST /iclock/cdata' /var/log/nginx/access.log /var/log/nginx/access.log.* 2>/dev/null | tail -40",
    "echo '=== iclock getrequest unique IPs last 7d ==='",
    "grep -h 'iclock/getrequest' /var/log/nginx/access.log /var/log/nginx/access.log.* 2>/dev/null | awk '{print $1}' | sort | uniq -c | sort -rn | head -20",
    "echo '=== iclock any today ==='",
    "grep -h 'iclock' /var/log/nginx/access.log 2>/dev/null | tail -80",
    "echo '=== nginx listen ports ==='",
    "ss -lntp | grep -E ':80|:8001|:8002' || true",
    "echo '=== iclock locations in nginx ==='",
    "grep -Rn 'location /iclock' /etc/nginx/ 2>/dev/null | head -15",
]


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    for cmd in CMDS:
        _, o, e = c.exec_command(cmd, timeout=60)
        out = (o.read() + e.read()).decode("utf-8", "replace")
        print(out)
    c.close()


if __name__ == "__main__":
    main()
