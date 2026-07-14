"""Deploy monthly attendance + GPS bypass removal + raw map."""
from __future__ import annotations

import io
import os
import tarfile
import time
from pathlib import Path

import paramiko

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")

FILES = [
    "backend/main.py",
    "backend/models/sheets.py",
    "backend/routers/attendance.py",
    "backend/routers/iclock.py",
    "backend/routers/employees.py",
    "backend/utils/map_raw_attendance.py",
    "backend/utils/scanner_employee.py",
    "frontend/dist/",
]


def pack() -> bytes:
    buf = io.BytesIO()
    n = 0
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in FILES:
            path = ROOT / rel
            if path.is_dir():
                for f in path.rglob("*"):
                    if f.is_file():
                        tar.add(f, arcname=f.relative_to(ROOT).as_posix())
                        n += 1
            else:
                tar.add(path, arcname=rel)
                n += 1
    print(f"packed {n}")
    return buf.getvalue()


def main() -> None:
    if not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("build frontend first")
    data = pack()
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/salarybox_monthly.tgz", "wb") as f:
        f.write(data)
    sftp.close()
    cmd = r"""
set -e
tar -xzf /tmp/salarybox_monthly.tgz -C /opt/salary-box-app
mkdir -p /opt/salary-box-app/backend/data
systemctl restart salarybox-app
sleep 6
systemctl is-active salarybox-app
curl -sS -m 25 -o /tmp/h.json -w 'health:%{http_code}\n' http://127.0.0.1:8000/api/health || true
head -c 200 /tmp/h.json; echo
"""
    _, o, e = c.exec_command(cmd, timeout=90)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    print(e.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    c.close()
    time.sleep(3)


if __name__ == "__main__":
    main()
