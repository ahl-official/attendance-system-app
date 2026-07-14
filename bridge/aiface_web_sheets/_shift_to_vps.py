import os
import io
import tarfile
import time
from pathlib import Path

import paramiko

PASS = os.environ.get("VPS_PASS", "")
HOST = "103.204.169.245"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")

if not PASS:
    raise SystemExit("VPS_PASS required")


def tarball() -> bytes:
    buf = io.BytesIO()
    include = [
        "backend",
        "frontend/dist",
        "bridge/aiface_web_sheets/aiface_web_to_sheets.py",
        "bridge/aiface_web_sheets/map_raw_to_attendance.py",
        "bridge/aiface_web_sheets/requirements.txt",
        "bridge/aiface_web_sheets/apps_script.gs",
        "bridge/aiface_web_sheets/VPS_CLOUD_PUSH_SETUP.md",
        "bridge/aiface_web_sheets/INTERIM_SETUP.md",
    ]
    skip = {".venv", "node_modules", "__pycache__", ".git"}
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for item in include:
            src = ROOT / item
            if not src.exists():
                continue
            if src.is_file():
                tar.add(src, arcname=item.replace("\\", "/"))
            else:
                for f in src.rglob("*"):
                    if f.is_file() and not any(p in skip for p in f.parts):
                        tar.add(f, arcname=str(f.relative_to(ROOT)).replace("\\", "/"))
        sa = ROOT / "backend" / "service_account.json"
        if sa.exists():
            tar.add(sa, arcname="backend/service_account.json")
    return buf.getvalue()


SETUP = r"""
set -e
cd /opt/salary-box-app
tar -xzf /tmp/salary-box-sync.tar.gz -C /opt/salary-box-app
. .venv/bin/activate
pip install -q -r backend/requirements.txt
pip install -q -r bridge/aiface_web_sheets/requirements.txt

# Env for bridge scripts (cloud push is primary; these are for manual tools)
cat > /opt/salary-box-app/bridge/aiface_web_sheets/.env <<'EOF'
AIFACE_IP=127.0.0.1
AIFACE_PORT=19229
AIFACE_SN=AYTD26044332
AIFACE_WEB_PASSWORD=123
GOOGLE_SPREADSHEET_ID=1vRNv44R5SohaZVMiFGbGntevFS1rs9yhsiCtnHXb5hE
GOOGLE_SERVICE_ACCOUNT_JSON=/opt/salary-box-app/backend/service_account.json
APPS_SCRIPT_URL=
INGEST_SECRET=
POLL_INTERVAL_SECONDS=60
STATE_DB=/opt/salary-box-app/bridge/aiface_web_sheets/aiface_live_count_state.db
EOF

systemctl restart salarybox-app
sleep 2
systemctl is-active salarybox-app
curl -sS "http://127.0.0.1:8000/iclock/cdata?SN=AYTD26044332&options=all" | head -5
echo
curl -sS http://127.0.0.1:8000/api/health | head -c 300
echo
ls -la /opt/salary-box-app/bridge/aiface_web_sheets/
"""

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect(HOST, username="root", password=PASS, timeout=30)
print("packaging...")
data = tarball()
print(f"size={len(data)//1024}KB uploading...")
sftp = c.open_sftp()
with sftp.file("/tmp/salary-box-sync.tar.gz", "wb") as f:
    f.write(data)
sftp.close()
_, stdout, stderr = c.exec_command(SETUP, timeout=300)
out = stdout.read().decode("utf-8", "replace")
err = stderr.read().decode("utf-8", "replace")
print(out[-4000:])
if err:
    print("STDERR:", err[-1500:])
print("exit", stdout.channel.recv_exit_status())
c.close()
print("DONE")
