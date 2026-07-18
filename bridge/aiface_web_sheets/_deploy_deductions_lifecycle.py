"""Build frontend and deploy deductions + lifecycle + late policy to VPS."""
from __future__ import annotations

import io
import os
import subprocess
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
KEY_PATH = ROOT / "bridge" / "aiface_web_sheets" / "vps_tunnel_watchdog_ed25519"

FILES = [
    "frontend/dist/",
    "backend/main.py",
    "backend/models/sheets.py",
    "backend/routers/attendance.py",
    "backend/routers/deductions.py",
    "backend/routers/lifecycle.py",
    "backend/routers/employees.py",
    "backend/routers/settings.py",
    "backend/utils/late_policy.py",
    "backend/utils/lifecycle.py",
    "backend/utils/salary_calculator.py",
    "backend/utils/seed_late_allowances.py",
    "backend/utils/branch_settings.py",
]


def connect() -> paramiko.SSHClient:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    if KEY_PATH.is_file():
        key = paramiko.Ed25519Key.from_private_key_file(str(KEY_PATH))
        c.connect(HOST, username="root", pkey=key, timeout=25)
        return c
    env_path = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    pw = os.environ.get("VPS_PASS", "").strip()
    if not pw and env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("VPS_PASS="):
                pw = line.split("=", 1)[1].strip().strip('"').strip("'")
                break
    if not pw:
        raise SystemExit("Need SSH key or VPS_PASS")
    c.connect(HOST, username="root", password=pw, timeout=25)
    return c


def main() -> None:
    print("Building frontend…")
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
            else:
                raise SystemExit(f"Missing path: {path}")

    print(f"Upload package ({buf.tell()} bytes)…")
    c = connect()
    sftp = c.open_sftp()
    with sftp.file("/tmp/deductions_lifecycle.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    remote = r"""
set -e
tar -xzf /tmp/deductions_lifecycle.tgz -C /opt/salary-box-app
systemctl restart salarybox-app
sleep 4
systemctl is-active salarybox-app
cd /opt/salary-box-app/backend
PY=/opt/salary-box-app/.venv/bin/python
[ -x "$PY" ] || PY=/opt/salary-box-app/venv/bin/python
$PY - <<'PY'
from models.sheets import init_sheets
from utils.seed_late_allowances import seed_late_allowances
init_sheets()
print("seed:", seed_late_allowances())
PY
curl -sS -m 10 http://127.0.0.1:8000/api/health | head -c 160; echo
grep -l deductions /opt/salary-box-app/backend/main.py && echo main_ok
ls /opt/salary-box-app/backend/routers/deductions.py /opt/salary-box-app/backend/routers/lifecycle.py
grep -l listDeductions /opt/salary-box-app/frontend/dist/assets/*.js | head -1 || true
grep -l getLifecycleMilestones /opt/salary-box-app/frontend/dist/assets/*.js | head -1 || true
"""
    _, o, e = c.exec_command(remote, timeout=180)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR:", err[-1200:])
    c.close()
    print("Deployed — hard refresh https://103.204.169.245.sslip.io")


if __name__ == "__main__":
    main()
