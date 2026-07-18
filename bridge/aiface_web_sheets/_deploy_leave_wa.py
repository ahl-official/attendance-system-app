"""Deploy leave -> WhatsApp admin notify."""
from __future__ import annotations

import io
import subprocess
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
KEY_PATH = ROOT / "bridge" / "aiface_web_sheets" / "vps_tunnel_watchdog_ed25519"
FILES = [
    "frontend/dist/",
    "backend/routers/leaves.py",
    "backend/utils/waha_client.py",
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
    c.connect("103.204.169.245", username="root", pkey=key, timeout=25)
    sftp = c.open_sftp()
    with sftp.file("/tmp/leave_wa.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()
    _, o, e = c.exec_command(r"""
set -e
rm -rf /opt/salary-box-app/frontend/dist
tar -xzf /tmp/leave_wa.tgz -C /opt/salary-box-app
systemctl restart salarybox-app
sleep 6
systemctl is-active salarybox-app
grep -n notify_admins_leave /opt/salary-box-app/backend/routers/leaves.py
curl -sS -m 15 http://127.0.0.1:8000/api/health | head -c 100; echo
# quick unit: admin chat id resolution
cd /opt/salary-box-app/backend
/opt/salary-box-app/.venv/bin/python - <<'PY'
from utils.waha_client import admin_chat_ids, phone_to_chat_id
print('sample', phone_to_chat_id('9930068840'))
ids = admin_chat_ids()
print('admin_chats', len(ids), ids[:5])
PY
""", timeout=120)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR:", err[-800:].encode("ascii", "replace").decode())
    c.close()
    print("Deployed leave WhatsApp notify")


if __name__ == "__main__":
    main()
