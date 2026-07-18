"""Build + deploy staff profile edit / OT UI to VPS."""
from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
KEY_PATH = ROOT / "bridge" / "aiface_web_sheets" / "vps_tunnel_watchdog_ed25519"

FILES = [
    "frontend/dist/",
    "backend/routers/employees.py",
    "backend/routers/payroll.py",
]


def main() -> None:
    subprocess.check_call(["npm", "run", "build"], cwd=str(ROOT / "frontend"), shell=True)
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in FILES:
            path = ROOT / rel
            if path.is_dir():
                for f in path.rglob("*"):
                    if f.is_file():
                        tar.add(f, arcname=f.relative_to(ROOT).as_posix())
            else:
                tar.add(path, arcname=rel)

    key = paramiko.Ed25519Key.from_private_key_file(str(KEY_PATH))
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", pkey=key, timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/staff_ot.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()
    _, o, e = c.exec_command(
        "set -e; tar -xzf /tmp/staff_ot.tgz -C /opt/salary-box-app; "
        "systemctl restart salarybox-app; sleep 3; systemctl is-active salarybox-app; "
        "curl -sS -m 10 http://127.0.0.1:8000/api/health | head -c 100; echo; "
        "grep -l prev_ot_hours /opt/salary-box-app/backend/routers/employees.py && echo emp_api_ok; "
        "ls /opt/salary-box-app/frontend/dist/assets/*.js | head -1",
        timeout=90,
    )
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR:", err[-800:])
    c.close()
    print("Deployed — hard refresh https://103.204.169.245.sslip.io")


if __name__ == "__main__":
    main()
