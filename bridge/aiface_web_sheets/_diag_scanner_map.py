"""Diagnose scanner ingest + remount map path."""
from __future__ import annotations

import json
import os
import urllib.request

import paramiko

PASS = os.environ["VPS_PASS"]
BASE = "https://103.204.169.245.sslip.io"


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect("103.204.169.245", username="root", password=PASS, timeout=25)
    cmd = r"""
set +e
echo '=== services ==='
systemctl is-active salarybox-app; systemctl is-active salarybox-aiface-sync
echo '=== iclock nginx access (today) ==='
grep -E 'iclock|ATTLOG|cdata' /var/log/nginx/access.log 2>/dev/null | tail -30
echo '=== app journal iclock/map ==='
journalctl -u salarybox-app --since '2 hours ago' --no-pager | grep -iE 'iclock|attlog|map_raw|Raw_|scanner|ERROR' | tail -40
echo '=== tunnel env ==='
systemctl cat salarybox-aiface-sync 2>/dev/null | head -40
ls -la /opt/salary-box-aiface-sync 2>/dev/null | head
"""
    _, o, e = c.exec_command(cmd, timeout=60)
    out = o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")
    print(out)
    c.close()

    # Login + scanner status + map
    tok = json.loads(
        urllib.request.urlopen(
            urllib.request.Request(
                BASE + "/api/auth/login",
                data=json.dumps({"phone": "7021247525"}).encode(),
                headers={"Content-Type": "application/json"},
                method="POST",
            ),
            timeout=40,
        ).read()
    )["token"]

    req = urllib.request.Request(
        BASE + "/api/settings/scanner-status",
        headers={"Authorization": f"Bearer {tok}"},
    )
    status = json.loads(urllib.request.urlopen(req, timeout=40).read().decode())
    print("scanner-status:", json.dumps(status, ensure_ascii=True)[:1200])

    req = urllib.request.Request(
        BASE + "/api/attendance/map-raw",
        data=b"{}",
        headers={"Authorization": f"Bearer {tok}", "Content-Type": "application/json"},
        method="POST",
    )
    mapped = json.loads(urllib.request.urlopen(req, timeout=120).read().decode())
    print("map-raw:", json.dumps(mapped, ensure_ascii=True))


if __name__ == "__main__":
    main()
