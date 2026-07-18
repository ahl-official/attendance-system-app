"""Deploy Salon-only WA rules + always-on WAHA watchdog timer to VPS."""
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
    "backend/main.py",
    "backend/models/sheets.py",
    "backend/routers/whatsapp.py",
    "backend/utils/whatsapp_parse.py",
    "backend/utils/whatsapp_match.py",
    "backend/utils/waha_config.py",
    "backend/utils/waha_client.py",
    "backend/utils/waha_watchdog.py",
    "backend/utils/salary_calculator.py",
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
    with sftp.file("/tmp/wa_salon.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    remote = r"""
set -e
rm -rf /opt/salary-box-app/frontend/dist
tar -xzf /tmp/wa_salon.tgz -C /opt/salary-box-app

mkdir -p /etc/salarybox
# Build env file for watchdog from existing drop-in (preserve secrets already on VPS)
python3 - <<'PY'
from pathlib import Path
src = Path("/etc/systemd/system/salarybox-app.service.d/whatsapp.conf")
out = Path("/etc/salarybox/waha.env")
lines = []
if src.exists():
    for line in src.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("Environment="):
            lines.append(line[len("Environment="):])
# ensure webhook URL for watchdog
if not any(l.startswith("WA_WEBHOOK_URL=") for l in lines):
    lines.append("WA_WEBHOOK_URL=https://103.204.169.245.sslip.io/api/whatsapp/webhook")
if not any(l.startswith("WA_ONEINBOX_WEBHOOK=") for l in lines):
    lines.append("WA_ONEINBOX_WEBHOOK=https://oneinbox.hairscalptradingco.com/api/waha/webhook/ahlaiteam")
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
out.chmod(0o600)
print("wrote", out, "keys", [l.split("=",1)[0] for l in lines])
PY

cat > /etc/systemd/system/salarybox-waha-watchdog.service <<'EOF'
[Unit]
Description=Ensure WAHA ahlaiteam webhook always points at Salary Box
After=network-online.target salarybox-app.service
Wants=network-online.target

[Service]
Type=oneshot
EnvironmentFile=/etc/salarybox/waha.env
WorkingDirectory=/opt/salary-box-app/backend
ExecStart=/opt/salary-box-app/.venv/bin/python /opt/salary-box-app/backend/utils/waha_watchdog.py
EOF

cat > /etc/systemd/system/salarybox-waha-watchdog.timer <<'EOF'
[Unit]
Description=Run WAHA webhook watchdog every 2 minutes

[Timer]
OnBootSec=30s
OnUnitActiveSec=2min
AccuracySec=15s
Unit=salarybox-waha-watchdog.service

[Install]
WantedBy=timers.target
EOF

# Keep app in TEST until user asks for PROD; ensure penalty env present
mkdir -p /etc/systemd/system/salarybox-app.service.d
if [ -f /etc/systemd/system/salarybox-app.service.d/whatsapp.conf ]; then
  grep -q WA_UNAPPROVED_PENALTY_DAYS /etc/systemd/system/salarybox-app.service.d/whatsapp.conf || \
    echo 'Environment=WA_UNAPPROVED_PENALTY_DAYS=2' >> /etc/systemd/system/salarybox-app.service.d/whatsapp.conf
  if grep -q '^Environment=WA_MODE=' /etc/systemd/system/salarybox-app.service.d/whatsapp.conf; then
    sed -i 's/^Environment=WA_MODE=.*/Environment=WA_MODE=TEST/' /etc/systemd/system/salarybox-app.service.d/whatsapp.conf
  else
    echo 'Environment=WA_MODE=TEST' >> /etc/systemd/system/salarybox-app.service.d/whatsapp.conf
  fi
fi

systemctl daemon-reload
systemctl enable --now salarybox-waha-watchdog.timer
systemctl restart salarybox-app
systemctl start salarybox-waha-watchdog.service
sleep 5
systemctl is-active salarybox-app
systemctl is-active salarybox-waha-watchdog.timer
systemctl list-timers salarybox-waha-watchdog.timer --no-pager
echo '=== watchdog log ==='
journalctl -u salarybox-waha-watchdog.service -n 25 --no-pager || true
curl -sS -m 10 http://127.0.0.1:8000/api/health | head -c 120; echo
grep -n "Salon only\|is_salon" /opt/salary-box-app/backend/utils/salary_calculator.py | head -5
ls /opt/salary-box-app/frontend/dist/assets/*.js | head -1
"""
    _, o, e = c.exec_command(remote, timeout=180)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR:", err[-1500:])
    c.close()
    print("Deployed Salon-only WA + watchdog timer")


if __name__ == "__main__":
    main()
