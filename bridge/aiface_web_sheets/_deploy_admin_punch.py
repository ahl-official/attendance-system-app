"""Build frontend and deploy Admin punch tab to VPS."""
from __future__ import annotations

import io
import os
import subprocess
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
PASS = os.environ["VPS_PASS"]


def main() -> None:
    subprocess.check_call(["npm", "run", "build"], cwd=str(ROOT / "frontend"), shell=True)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        dist = ROOT / "frontend" / "dist"
        for p in dist.rglob("*"):
            if p.is_file():
                tar.add(p, arcname=str(p.relative_to(ROOT)).replace("\\", "/"))
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/admin_punch.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()
    _, o, e = c.exec_command(
        "set -e; tar -xzf /tmp/admin_punch.tgz -C /opt/salary-box-app; "
        "systemctl restart salarybox-app; sleep 2; systemctl is-active salarybox-app",
        timeout=60,
    )
    print(o.read().decode("utf-8", "replace"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print(err.encode("ascii", "replace").decode()[-500:])
    c.close()
    print("deployed")


if __name__ == "__main__":
    main()
