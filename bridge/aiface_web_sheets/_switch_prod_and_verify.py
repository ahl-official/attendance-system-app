"""Switch WA to PROD, sync latest code, and verify tunnel + VPS health."""
from __future__ import annotations

import io
import json
import subprocess
import tarfile
import time
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
KEY_PATH = ROOT / "bridge" / "aiface_web_sheets" / "vps_tunnel_watchdog_ed25519"
PUBLIC = "https://103.204.169.245.sslip.io"

FILES = [
    "frontend/dist/",
    "backend/main.py",
    "backend/models/sheets.py",
    "backend/routers/whatsapp.py",
    "backend/routers/employees.py",
    "backend/routers/payroll.py",
    "backend/routers/deductions.py",
    "backend/routers/lifecycle.py",
    "backend/utils/whatsapp_parse.py",
    "backend/utils/whatsapp_match.py",
    "backend/utils/waha_config.py",
    "backend/utils/waha_client.py",
    "backend/utils/waha_watchdog.py",
    "backend/utils/salary_calculator.py",
    "backend/utils/late_policy.py",
    "backend/utils/lifecycle.py",
    "backend/utils/seed_late_allowances.py",
]


def ssh() -> paramiko.SSHClient:
    key = paramiko.Ed25519Key.from_private_key_file(str(KEY_PATH))
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", pkey=key, timeout=25)
    return c


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 120) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    return (out + (("\nERR:\n" + err) if err.strip() else "")).encode("ascii", "replace").decode()


def main() -> None:
    print("1) Build frontend…")
    subprocess.check_call(["npm", "run", "build"], cwd=str(ROOT / "frontend"), shell=True)

    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in FILES:
            path = ROOT / rel
            if not path.exists():
                print("skip missing", rel)
                continue
            if path.is_dir():
                for f in path.rglob("*"):
                    if f.is_file():
                        tar.add(f, arcname=f.relative_to(ROOT).as_posix())
            else:
                tar.add(path, arcname=rel)

    c = ssh()
    print("2) Upload + switch PROD + restart…")
    sftp = c.open_sftp()
    with sftp.file("/tmp/prod_sync.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    print(run(c, r"""
set -e
rm -rf /opt/salary-box-app/frontend/dist
tar -xzf /tmp/prod_sync.tgz -C /opt/salary-box-app

# Force PROD in systemd drop-in
mkdir -p /etc/systemd/system/salarybox-app.service.d
CONF=/etc/systemd/system/salarybox-app.service.d/whatsapp.conf
if [ -f "$CONF" ]; then
  if grep -q '^Environment=WA_MODE=' "$CONF"; then
    sed -i 's/^Environment=WA_MODE=.*/Environment=WA_MODE=PROD/' "$CONF"
  else
    echo 'Environment=WA_MODE=PROD' >> "$CONF"
  fi
  grep -q WA_UNAPPROVED_PENALTY_DAYS "$CONF" || echo 'Environment=WA_UNAPPROVED_PENALTY_DAYS=2' >> "$CONF"
else
  cat > "$CONF" <<'EOF'
[Service]
Environment=WA_MODE=PROD
Environment=WA_UNAPPROVED_PENALTY_DAYS=2
EOF
fi

# Refresh /etc/salarybox/waha.env for watchdog
python3 - <<'PY'
from pathlib import Path
src = Path("/etc/systemd/system/salarybox-app.service.d/whatsapp.conf")
out = Path("/etc/salarybox/waha.env")
out.parent.mkdir(parents=True, exist_ok=True)
lines = []
if src.exists():
    for line in src.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if line.startswith("Environment="):
            lines.append(line[len("Environment="):])
# force PROD in env file too
lines = [l if not l.startswith("WA_MODE=") else "WA_MODE=PROD" for l in lines]
if not any(l.startswith("WA_MODE=") for l in lines):
    lines.append("WA_MODE=PROD")
if not any(l.startswith("WA_WEBHOOK_URL=") for l in lines):
    lines.append("WA_WEBHOOK_URL=https://103.204.169.245.sslip.io/api/whatsapp/webhook")
if not any(l.startswith("WA_ONEINBOX_WEBHOOK=") for l in lines):
    lines.append("WA_ONEINBOX_WEBHOOK=https://oneinbox.hairscalptradingco.com/api/waha/webhook/ahlaiteam")
out.write_text("\n".join(lines) + "\n", encoding="utf-8")
out.chmod(0o600)
print("waha.env WA_MODE=", next((l.split("=",1)[1] for l in lines if l.startswith("WA_MODE=")), "?"))
PY

systemctl daemon-reload
systemctl enable --now salarybox-app salarybox-waha-watchdog.timer salarybox-map-raw.timer 2>/dev/null || true
systemctl enable --now salarybox-aiface-sync 2>/dev/null || true
systemctl restart salarybox-app
systemctl start salarybox-waha-watchdog.service || true
sleep 5
systemctl is-active salarybox-app
systemctl is-active salarybox-waha-watchdog.timer
systemctl is-active salarybox-map-raw.timer || true
systemctl is-active salarybox-aiface-sync || true
"""))

    print("3) Health + PROD confirmation…")
    print(run(c, r"""
set -e
# App health
echo '=== health ==='
curl -sS -m 15 http://127.0.0.1:8000/api/health
echo
# Env mode from process
echo '=== WA_MODE in process ==='
tr '\0' '\n' < /proc/$(systemctl show -p MainPID --value salarybox-app)/environ 2>/dev/null | grep -E '^WA_MODE=|^WAHA_SESSION=|^WA_UNAPPROVED' || true
# OpenAPI whatsapp routes
echo '=== whatsapp routes ==='
curl -sS -m 15 http://127.0.0.1:8000/openapi.json | python3 -c "import sys,json; print([k for k in json.load(sys.stdin).get('paths',{}) if 'whatsapp' in k])"
# Public HTTPS
echo '=== public https ==='
curl -skS -m 15 https://127.0.0.1/api/health -H 'Host: 103.204.169.245.sslip.io' | head -c 180; echo
# WAHA watchdog
echo '=== waha watchdog ==='
journalctl -u salarybox-waha-watchdog.service -n 8 --no-pager
# Scanner tunnel target from aiface sync env if present
echo '=== aiface sync ==='
systemctl cat salarybox-aiface-sync 2>/dev/null | grep -E 'AIFACE|Environment|ExecStart' | head -20 || true
# Confirm scanner public URL reachable from VPS
echo '=== scanner tunnel pull ==='
curl -sS -m 12 -o /dev/null -w 'scanner_http=%{http_code}\n' https://scanner.hairscalptradingco.com/ || true
# Confirm WAHA session from VPS
echo '=== waha session ==='
set -a; source /etc/salarybox/waha.env; set +a
python3 - <<'PY'
import json, os, urllib.request
base=os.environ.get('WAHA_BASE_URL','').rstrip('/')
key=os.environ.get('WAHA_API_KEY','')
session=os.environ.get('WAHA_SESSION','ahlaiteam')
req=urllib.request.Request(base+f'/api/sessions/{session}', headers={'X-Api-Key':key,'User-Agent':'SalaryBox-Confirm/1.0','Accept':'application/json'})
with urllib.request.urlopen(req, timeout=20) as r:
    data=json.loads(r.read().decode())
hooks=[h.get('url') for h in ((data.get('config') or {}).get('webhooks') or [])]
print('status', data.get('status'))
print('webhooks', hooks)
sb='https://103.204.169.245.sslip.io/api/whatsapp/webhook'
print('salarybox_webhook', sb in hooks)
print('oneinbox_webhook', any('oneinbox' in (u or '') for u in hooks))
PY
"""))

    print("4) Local tunnel service check (Windows)…")
    c.close()

    # Local cloudflared service
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "Get-Service CloudflaredTunnel -ErrorAction SilentlyContinue | Select-Object Name,Status,StartType | Format-List"],
            text=True, stderr=subprocess.STDOUT,
        )
        print(out)
    except Exception as exc:
        print("CloudflaredTunnel check:", exc)

    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command",
             "try { (Invoke-WebRequest -Uri 'https://scanner.hairscalptradingco.com/' -UseBasicParsing -TimeoutSec 12).StatusCode } catch { $_.Exception.Message }"],
            text=True, stderr=subprocess.STDOUT,
        )
        print("scanner tunnel from laptop:", out.strip())
    except Exception as exc:
        print("scanner check:", exc)

    print("DONE — PROD switch + verify complete")


if __name__ == "__main__":
    main()
