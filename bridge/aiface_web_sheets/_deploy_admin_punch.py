"""Build frontend and deploy admin manual punch edit to VPS."""
from __future__ import annotations

import io
import os
import subprocess
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"

FILES = [
    "frontend/dist/",
    "backend/models/sheets.py",
    "backend/routers/attendance.py",
]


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
    raise SystemExit("Set VPS_PASS in bridge/aiface_web_sheets/.env or environment")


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
            elif path.is_file():
                tar.add(path, arcname=rel)

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/admin_punch.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()
    _, o, e = c.exec_command(
        "set -e; tar -xzf /tmp/admin_punch.tgz -C /opt/salary-box-app; "
        "systemctl restart salarybox-app; sleep 3; systemctl is-active salarybox-app; "
        "grep -l admin/set-day /opt/salary-box-app/backend/routers/attendance.py && echo api_ok; "
        "grep -l adminSetDayAttendance /opt/salary-box-app/frontend/dist/assets/*.js | head -1; "
        "curl -sS -m 10 http://127.0.0.1:8000/api/health | head -c 120; echo",
        timeout=90,
    )
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR:", err[-800:])
    c.close()
    print("Admin punch edit deployed — hard refresh https://103.204.169.245.sslip.io")


if __name__ == "__main__":
    main()
