"""Deploy WhatsApp automation + configure WAHA webhook (TEST mode)."""
from __future__ import annotations

import io
import json
import subprocess
import tarfile
import urllib.error
import urllib.request
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"
KEY_PATH = ROOT / "bridge" / "aiface_web_sheets" / "vps_tunnel_watchdog_ed25519"

# Secrets for VPS env only — set WAHA_API_KEY in environment before running
WAHA_BASE_URL = "https://waha.hairscalptradingco.com"
WAHA_API_KEY = __import__("os").environ.get("WAHA_API_KEY", "")
WAHA_SESSION = "ahlaiteam"
LIVE_GROUP_ID = "919967123333-1502260964@g.us"
WA_WEBHOOK_SECRET = __import__("os").environ.get("WA_WEBHOOK_SECRET", "sb-wa-hook-7f3a9c2e")
WEBHOOK_URL = f"https://103.204.169.245.sslip.io/api/whatsapp/webhook"

FILES = [
    "frontend/dist/",
    "backend/main.py",
    "backend/models/sheets.py",
    "backend/routers/whatsapp.py",
    "backend/utils/whatsapp_parse.py",
    "backend/utils/whatsapp_match.py",
    "backend/utils/waha_config.py",
    "backend/utils/waha_client.py",
    "backend/utils/salary_calculator.py",
    "backend/.env.example",
]


def configure_waha_webhook() -> None:
    """Attach webhook to existing WAHA session (best-effort)."""
    # Try update session config — endpoints vary by WAHA version
    headers = {
        "X-Api-Key": WAHA_API_KEY,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    body = {
        "webhooks": [
            {
                "url": WEBHOOK_URL,
                "events": ["message"],
                "customHeaders": [
                    {"name": "X-Webhook-Secret", "value": WA_WEBHOOK_SECRET},
                ],
                "retries": {"policy": "constant", "delaySeconds": 2, "attempts": 10},
            }
        ]
    }
    candidates = [
        f"{WAHA_BASE_URL}/api/sessions/{WAHA_SESSION}",
        f"{WAHA_BASE_URL}/api/sessions/{WAHA_SESSION}/config",
        f"{WAHA_BASE_URL}/api/{WAHA_SESSION}/config",
    ]
    for url in candidates:
        for method in ("PUT", "POST", "PATCH"):
            req = urllib.request.Request(
                url,
                data=json.dumps({"config": body} if "config" not in url else body).encode(),
                method=method,
                headers=headers,
            )
            try:
                with urllib.request.urlopen(req, timeout=20) as resp:
                    print(f"WAHA webhook config {method} {url} -> {resp.status}")
                    return
            except urllib.error.HTTPError as exc:
                print(f"WAHA {method} {url} -> {exc.code}")
            except Exception as exc:
                print(f"WAHA {method} {url} err: {exc}")
    print("WAHA webhook auto-config failed — set webhook manually in WAHA UI to:", WEBHOOK_URL)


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
            else:
                tar.add(path, arcname=rel)

    key = paramiko.Ed25519Key.from_private_key_file(str(KEY_PATH))
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", pkey=key, timeout=25)

    sftp = c.open_sftp()
    with sftp.file("/tmp/whatsapp_auto.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()

    dropin = f"""[Service]
Environment=WA_MODE=TEST
Environment=WAHA_BASE_URL={WAHA_BASE_URL}
Environment=WAHA_API_KEY={WAHA_API_KEY}
Environment=WAHA_SESSION={WAHA_SESSION}
Environment=SENDER_NUMBER=918433838505@c.us
Environment=LIVE_GROUP_NAME=AESTHETIQUE ATTENDENCE
Environment=LIVE_GROUP_ID={LIVE_GROUP_ID}
Environment=TEST_GROUP_ID={LIVE_GROUP_ID}
Environment=TIMEZONE=Asia/Kolkata
Environment=WA_WEBHOOK_SECRET={WA_WEBHOOK_SECRET}
Environment=WA_UNAPPROVED_PENALTY_DAYS=2
"""

    remote = f"""
set -e
rm -rf /opt/salary-box-app/frontend/dist
tar -xzf /tmp/whatsapp_auto.tgz -C /opt/salary-box-app
mkdir -p /etc/systemd/system/salarybox-app.service.d
cat > /etc/systemd/system/salarybox-app.service.d/whatsapp.conf <<'EOF'
{dropin}
EOF
systemctl daemon-reload
systemctl restart salarybox-app
sleep 5
systemctl is-active salarybox-app
cd /opt/salary-box-app/backend
/opt/salary-box-app/.venv/bin/python - <<'PY'
from models.sheets import init_sheets
init_sheets()
print('sheets_ok')
PY
curl -sS -m 10 http://127.0.0.1:8000/api/health | head -c 160; echo
curl -sS -m 10 http://127.0.0.1:8000/openapi.json | python3 -c "import sys,json; p=json.load(sys.stdin)['paths']; print([k for k in p if 'whatsapp' in k])"
ls /opt/salary-box-app/frontend/dist/assets/*.js | head -1
"""
    _, o, e = c.exec_command(remote, timeout=180)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode("ascii"))
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR:", err[-1500:])
    c.close()

    print("Configuring WAHA webhook…")
    configure_waha_webhook()
    print("Done. Webhook URL:", WEBHOOK_URL)
    print("Hard refresh https://103.204.169.245.sslip.io — More → WhatsApp")


if __name__ == "__main__":
    main()
