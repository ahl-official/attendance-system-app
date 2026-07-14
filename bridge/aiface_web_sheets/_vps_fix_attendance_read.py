"""Deploy attendance sheet read fix; pause heavy sync; remap Raw→attendance."""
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
    "backend/models/sheets.py",
    "backend/routers/attendance.py",
    "backend/main.py",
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
    with sftp.file("/tmp/salarybox_att.tgz", "wb") as f:
        f.write(data)
    sftp.close()
    cmd = r"""
set -e
tar -xzf /tmp/salarybox_att.tgz -C /opt/salary-box-app
# Pause tunnel sync so Sheets quota can recover (ADMS/cloud push is separate)
systemctl stop salarybox-aiface-sync || true
systemctl disable salarybox-aiface-sync || true
systemctl restart salarybox-app
sleep 5
systemctl is-active salarybox-app
curl -sS -m 25 -o /tmp/h.json -w 'health:%{http_code}\n' http://127.0.0.1:8000/api/health || true
head -c 220 /tmp/h.json; echo
"""
    _, o, e = c.exec_command(cmd, timeout=90)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    print(e.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    c.close()
    print("wait 75s for quota...")
    time.sleep(75)


if __name__ == "__main__":
    main()
