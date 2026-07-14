"""Deploy AiFace→Sheets sync on VPS, pointed at Cloudflare Tunnel URL."""
from __future__ import annotations

import io
import os
import tarfile
import textwrap
from pathlib import Path

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
TUNNEL = os.environ["AIFACE_BASE_URL"].rstrip("/")
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
REMOTE = "/opt/salary-box-aiface-sync"


def main() -> None:
    print("TUNNEL", TUNNEL)
    r = requests.post(
        f"{TUNNEL}/api",
        json={"password": "123", "cmd": "getlog", "index": 0},
        timeout=60,
    )
    print("tunnel probe", r.status_code, r.text[:120])

    buf = io.BytesIO()
    files = [
        "bridge/aiface_web_sheets/aiface_web_to_sheets.py",
        "bridge/aiface_web_sheets/requirements.txt",
        "backend/service_account.json",
    ]
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in files:
            p = ROOT / f
            tar.add(p, arcname=Path(f).name)

    env = textwrap.dedent(
        f"""\
        AIFACE_BASE_URL={TUNNEL}
        AIFACE_WEB_PASSWORD=123
        AIFACE_SN=AYTD26044332
        AIFACE_IP=192.168.5.229
        GOOGLE_SPREADSHEET_ID=1vRNv44R5SohaZVMiFGbGntevFS1rs9yhsiCtnHXb5hE
        GOOGLE_SERVICE_ACCOUNT_JSON={REMOTE}/service_account.json
        POLL_INTERVAL_SECONDS=30
        REQUEST_TIMEOUT_SECONDS=60
        GOOGLE_BATCH_SIZE=500
        MAX_PAGES_PER_CYCLE=20
        STATE_DB={REMOTE}/aiface_live_count_state.db
        APPS_SCRIPT_URL=
        INGEST_SECRET=
        """
    )
    unit = textwrap.dedent(
        f"""\
        [Unit]
        Description=Salary Box AiFace Cloudflare-tunnel sync
        After=network-online.target
        Wants=network-online.target

        [Service]
        Type=simple
        WorkingDirectory={REMOTE}
        EnvironmentFile={REMOTE}/.env
        ExecStart={REMOTE}/.venv/bin/python aiface_web_to_sheets.py
        Restart=always
        RestartSec=5

        [Install]
        WantedBy=multi-user.target
        """
    )

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 300) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")

    print(run(f"mkdir -p {REMOTE}"))
    sftp = c.open_sftp()
    with sftp.file("/tmp/aiface_sync.tgz", "wb") as f:
        f.write(buf.getvalue())
    with sftp.file(f"{REMOTE}/.env", "w") as f:
        f.write(env)
    with sftp.file("/tmp/salarybox-aiface-sync.service", "w") as f:
        f.write(unit)
    sftp.close()

    print(
        run(
            f"""
set -e
tar -xzf /tmp/aiface_sync.tgz -C {REMOTE}
cd {REMOTE}
ls -la
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q requests python-dotenv gspread google-auth
cp /tmp/salarybox-aiface-sync.service /etc/systemd/system/salarybox-aiface-sync.service
systemctl daemon-reload
systemctl enable salarybox-aiface-sync
systemctl restart salarybox-aiface-sync
sleep 6
systemctl is-active salarybox-aiface-sync
journalctl -u salarybox-aiface-sync -n 35 --no-pager
"""
        )
    )
    c.close()
    print("VPS_SYNC_OK")


if __name__ == "__main__":
    main()
