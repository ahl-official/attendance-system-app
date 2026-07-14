"""Diagnose salarybox backend on VPS."""
from __future__ import annotations

import os

import paramiko

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    cmd = r"""
set +e
echo '=== service ==='
systemctl is-active salarybox-app
systemctl status salarybox-app --no-pager -l | head -35
echo '=== listen ==='
ss -lntp | grep -E '8000|8001|8002|443|80' || true
echo '=== local curl ==='
curl -sS -m 8 -w '\nlocal_health:%{http_code}\n' http://127.0.0.1:8000/api/health | head -c 400
echo
curl -sS -m 8 -o /dev/null -w 'local_login_post:%{http_code}\n' -X POST http://127.0.0.1:8000/api/auth/login -H 'Content-Type: application/json' -d '{"phone":"7021247525"}'
echo '=== env / creds ==='
systemctl show salarybox-app -p Environment --no-pager | tr ' ' '\n' | grep -E 'GOOGLE|SHEET|APPS|SPREAD' || true
ls -la /opt/salary-box-app/backend/service_account.json /opt/salary-box-app/backend/.env 2>&1 | head -10
echo '=== recent logs ==='
journalctl -u salarybox-app -n 40 --no-pager
echo '=== nginx ==='
nginx -t 2>&1
curl -sS -m 8 -o /dev/null -w 'https_via_nginx:%{http_code}\n' -H 'Host: 103.204.169.245.sslip.io' https://127.0.0.1/api/health -k
"""
    _, o, e = c.exec_command(cmd, timeout=60)
    out = o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")
    err = e.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")
    print(out)
    if err.strip():
        print("STDERR:", err)
    c.close()


if __name__ == "__main__":
    main()
