"""Full project deploy to VPS (replaces Vercel hosting)."""
from __future__ import annotations

import io
import os
import tarfile
import time
from pathlib import Path

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
REMOTE = "/opt/salary-box-app"

# Paths relative to attendance-app/
INCLUDE_PREFIXES = [
    "backend/",
    "frontend/dist/",
]
EXCLUDE_PARTS = {
    ".venv",
    "__pycache__",
    ".git",
    "node_modules",
    "generated_reports",
    "local_data.json",
    ".pytest_cache",
}


def should_add(path: Path) -> bool:
    rel = path.relative_to(ROOT).as_posix()
    if any(p in path.parts for p in EXCLUDE_PARTS):
        return False
    if not any(rel == p.rstrip("/") or rel.startswith(p) for p in INCLUDE_PREFIXES):
        return False
    return path.is_file()


def main() -> None:
    dist = ROOT / "frontend" / "dist" / "index.html"
    if not dist.exists():
        raise SystemExit("frontend/dist missing — run npm run build first")

    buf = io.BytesIO()
    count = 0
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for path in ROOT.rglob("*"):
            if should_add(path):
                tar.add(path, arcname=path.relative_to(ROOT).as_posix())
                count += 1
    data = buf.getvalue()
    print(f"packed {count} files, {len(data)} bytes")

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 300) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")

    sftp = c.open_sftp()
    with sftp.file("/tmp/salarybox_full.tgz", "wb") as f:
        f.write(data)
    sftp.close()

    print(
        run(
            f"""
set -e
mkdir -p {REMOTE}
# keep existing service_account.json if present
test -f {REMOTE}/backend/service_account.json && cp {REMOTE}/backend/service_account.json /tmp/sa_backup.json || true
tar -xzf /tmp/salarybox_full.tgz -C {REMOTE}
if [ -f /tmp/sa_backup.json ]; then cp /tmp/sa_backup.json {REMOTE}/backend/service_account.json; fi
# venv
if [ ! -x {REMOTE}/.venv/bin/python ]; then
  python3 -m venv {REMOTE}/.venv
fi
{REMOTE}/.venv/bin/pip install -q --upgrade pip
{REMOTE}/.venv/bin/pip install -q -r {REMOTE}/backend/requirements.txt
# systemd unit
cat > /etc/systemd/system/salarybox-app.service <<'EOF'
[Unit]
Description=Salary Box Attendance App
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory={REMOTE}/backend
Environment=GOOGLE_SPREADSHEET_ID=1vRNv44R5SohaZVMiFGbGntevFS1rs9yhsiCtnHXb5hE
Environment=GOOGLE_SHEETS_CREDS_JSON={REMOTE}/backend/service_account.json
ExecStart={REMOTE}/.venv/bin/uvicorn main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable salarybox-app
systemctl restart salarybox-app
sleep 2
"""
        )
    )

    for i in range(20):
        out = run("curl -sS -m 2 http://127.0.0.1:8000/api/health || true")
        if '"status":"ok"' in out:
            print("READY", out[:120])
            break
        print("WAIT", i)
        time.sleep(2)
    else:
        print(run("journalctl -u salarybox-app -n 40 --no-pager"))
        raise SystemExit("app failed to become healthy")

    print(run("ls -la /opt/salary-box-app/frontend/dist | head"))
    c.close()

    time.sleep(1)
    h = requests.get(f"http://{HOST}:8002/api/health", timeout=20)
    print("public health", h.status_code, h.text[:100])
    page = requests.get(f"http://{HOST}:8002/", timeout=20)
    print("public home", page.status_code, "demo_phones" if "9000000000" in page.text else "clean")
    print("FULL_DEPLOY_OK")


if __name__ == "__main__":
    main()
