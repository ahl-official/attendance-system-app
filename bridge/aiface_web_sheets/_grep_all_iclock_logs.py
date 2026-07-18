"""Search all nginx logs for real scanner traffic."""
from __future__ import annotations

import os

import paramiko

HOST = "103.204.169.245"
PASS = os.environ.get("VPS_PASS", "LghVeujq1sa7Nbm")

CMD = r"""
echo '=== all POST cdata (exclude tests) ==='
zgrep -h 'POST /iclock/cdata' /var/log/nginx/access.log* 2>/dev/null | grep -v python-requests | grep -v curl | tail -40
echo '=== all getrequest (exclude tests) ==='
zgrep -h 'iclock/getrequest' /var/log/nginx/access.log* 2>/dev/null | grep -v python-requests | grep -v curl | tail -40
echo '=== port 8001 iclock ==='
zgrep -h 'iclock' /var/log/nginx/access.log* 2>/dev/null | grep ':8001' | tail -20
"""


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    _, o, e = c.exec_command(CMD, timeout=90)
    print((o.read() + e.read()).decode("utf-8", "replace"))
    c.close()


if __name__ == "__main__":
    main()
