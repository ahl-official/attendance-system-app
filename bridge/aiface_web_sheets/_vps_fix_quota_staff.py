"""Deploy quota-fix + staff list fix; slow aiface sync to recover Sheets quota."""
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
REMOTE = "/opt/salary-box-app"

FILES = [
    "backend/main.py",
    "backend/models/sheets.py",
    "backend/routers/employees.py",
    "frontend/dist/",
]


def pack() -> bytes:
    buf = io.BytesIO()
    count = 0
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in FILES:
            path = ROOT / rel
            if path.is_dir():
                for f in path.rglob("*"):
                    if f.is_file():
                        tar.add(f, arcname=f.relative_to(ROOT).as_posix())
                        count += 1
            elif path.is_file():
                tar.add(path, arcname=rel)
                count += 1
            else:
                raise SystemExit(f"missing {path}")
    print(f"packed {count} files")
    return buf.getvalue()


def main() -> None:
    dist = ROOT / "frontend" / "dist" / "index.html"
    if not dist.exists():
        raise SystemExit("build frontend first")

    data = pack()
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/salarybox_quota.tgz", "wb") as f:
        f.write(data)
    sftp.close()

    cmd = r"""
set -e
tar -xzf /tmp/salarybox_quota.tgz -C /opt/salary-box-app
# Slow tunnel sync — it was reading Raw_Attendance every ~30s and burning quota
if [ -f /etc/systemd/system/salarybox-aiface-sync.service ]; then
  mkdir -p /etc/systemd/system/salarybox-aiface-sync.service.d
  cat > /etc/systemd/system/salarybox-aiface-sync.service.d/override.conf <<'EOF'
[Service]
Environment=POLL_INTERVAL_SECONDS=300
EOF
  systemctl daemon-reload
  systemctl restart salarybox-aiface-sync || true
fi
systemctl restart salarybox-app
sleep 4
systemctl is-active salarybox-app
curl -sS -m 20 -o /tmp/h.json -w 'health:%{http_code}\n' http://127.0.0.1:8000/api/health || true
head -c 200 /tmp/h.json; echo
"""
    _, o, e = c.exec_command(cmd, timeout=90)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")
    if err.strip():
        print("STDERR:", err)
    c.close()
    print("waiting 70s for Sheets quota window to reset...")
    time.sleep(70)


if __name__ == "__main__":
    main()
