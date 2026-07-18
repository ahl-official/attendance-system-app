"""Deploy map + sheets Raw_Attendance header fix; map after cooldown."""
from __future__ import annotations

import io
import os
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
SECRET = "sb-map-raw-7f3a9c2e1d4b"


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
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in (
            "backend/utils/map_raw_attendance.py",
            "backend/models/sheets.py",
        ):
            tar.add(ROOT / rel, arcname=rel)

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/map_fix2.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    remote = f"""
set -e
tar -xzf /tmp/map_fix2.tgz -C /opt/salary-box-app
systemctl restart salarybox-app
sleep 10
systemctl is-active salarybox-app
sleep 50
curl -sS -m 240 -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8000/api/attendance/map-raw-internal
echo
"""
    _, o, e = c.exec_command(remote, timeout=360)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR", err.encode("ascii", "replace").decode("ascii")[-600:])
    c.close()


if __name__ == "__main__":
    main()
