"""Deploy scanner→employee stub sync + restart app; run one sync."""
from __future__ import annotations

import io
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
KEY = ROOT / "bridge" / "aiface_web_sheets" / "vps_tunnel_watchdog_ed25519"
HOST = "103.204.169.245"

FILES = [
    "backend/utils/scanner_user_sync.py",
    "backend/utils/scanner_device_pull.py",
    "backend/utils/scanner_auto_map.py",
    "backend/routers/employees.py",
]


def main() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in FILES:
            tar.add(ROOT / rel, arcname=rel.replace("backend/", ""))

    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(
        HOST,
        username="root",
        key_filename=str(KEY),
        timeout=25,
        allow_agent=False,
        look_for_keys=False,
    )
    sftp = c.open_sftp()
    with sftp.file("/tmp/scanner_user_sync.tgz", "wb") as f:
        f.write(buf.getvalue())
    sftp.close()

    cmd = r"""
set -e
cd /opt/salary-box-app/backend
tar -xzf /tmp/scanner_user_sync.tgz -C /opt/salary-box-app/backend

# Point pull env at permanent tunnel
python3 - <<'PY'
from pathlib import Path
path = Path("/opt/salary-box-app/scanner-pull.env")
text = path.read_text(encoding="utf-8") if path.exists() else ""
lines = [ln for ln in text.splitlines() if not ln.startswith("AIFACE_BASE_URL=")]
lines.append("AIFACE_BASE_URL=https://scanner.hairscalptradingco.com")
# keep interval for user sync
if not any(ln.startswith("USER_SYNC_INTERVAL_SECONDS=") for ln in lines):
    lines.append("USER_SYNC_INTERVAL_SECONDS=3600")
path.write_text("\n".join(lines) + "\n", encoding="utf-8")
print("scanner-pull.env updated")
PY

# Hourly user-sync timer (punches stay on salarybox-aiface-sync)
cat >/etc/systemd/system/salarybox-scanner-users.service <<'EOF'
[Unit]
Description=Salary Box sync scanner users to employees stubs
After=network-online.target

[Service]
Type=oneshot
WorkingDirectory=/opt/salary-box-app/backend
EnvironmentFile=/opt/salary-box-app/scanner-pull.env
ExecStart=/opt/salary-box-app/.venv/bin/python -m utils.scanner_device_pull --sync-users
EOF

cat >/etc/systemd/system/salarybox-scanner-users.timer <<'EOF'
[Unit]
Description=Hourly scanner user sync into Salary Box

[Timer]
OnBootSec=2min
OnUnitActiveSec=1h
Persistent=true

[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now salarybox-scanner-users.timer
systemctl restart salarybox-app

sleep 3
cd /opt/salary-box-app/backend
set -a
. /opt/salary-box-app/scanner-pull.env
set +a
/opt/salary-box-app/.venv/bin/python -m utils.scanner_device_pull --sync-users
systemctl is-active salarybox-app
systemctl list-timers salarybox-scanner-users.timer --no-pager
"""
    _, o, e = c.exec_command(cmd, timeout=300)
    out = (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")
    print(out)
    c.close()


if __name__ == "__main__":
    main()
