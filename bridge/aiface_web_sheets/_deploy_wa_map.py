"""Deploy WA group message → leave mapping."""
from __future__ import annotations

import io
import json
import subprocess
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
KEY_PATH = ROOT / "bridge" / "aiface_web_sheets" / "vps_tunnel_watchdog_ed25519"
FILES = [
    "frontend/dist/",
    "backend/models/sheets.py",
    "backend/routers/whatsapp.py",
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
    with sftp.file("/tmp/wa_map.tgz", "wb") as fh:
        fh.write(buf.getvalue())
    sftp.close()
    _, o, e = c.exec_command(r"""
set -e
rm -rf /opt/salary-box-app/frontend/dist
tar -xzf /tmp/wa_map.tgz -C /opt/salary-box-app
systemctl restart salarybox-app
sleep 8
systemctl is-active salarybox-app
for i in 1 2 3 4 5 6; do curl -sS -m 5 http://127.0.0.1:8000/api/health >/dev/null && break; sleep 2; done

# Smoke: map a sample approval (unique message id)
SECRET=$(grep WA_WEBHOOK_SECRET /etc/salarybox/waha.env | cut -d= -f2- | tr -d '"')
python3 - <<PY
import json, urllib.request, os, time
secret=open('/etc/salarybox/waha.env').read()
# parse secret
s=''
for line in secret.splitlines():
    if line.startswith('WA_WEBHOOK_SECRET='):
        s=line.split('=',1)[1].strip().strip('"')
mid='map_smoke_'+str(int(time.time()))
body={
  'event':'message',
  'session':'ahlaiteam',
  'payload':{
    'id': mid,
    'from':'919967123333-1502260964@g.us',
    'body':'''18/07/2026
Name: gauri
Department: Ahl
Type: half day
Reason: Mapping smoke test
Approved By: Daisy maam
Handover Done With: none''',
    'fromMe': False,
  }
}
req=urllib.request.Request(
  'http://127.0.0.1:8000/api/whatsapp/webhook',
  data=json.dumps(body).encode(),
  method='POST',
  headers={'Content-Type':'application/json','X-Webhook-Secret':s},
)
with urllib.request.urlopen(req, timeout=90) as r:
    data=json.loads(r.read().decode())
print('handled', data.get('handled'), 'match', data.get('match_status'))
print('mapped', data.get('mapped_leave'))
PY
""", timeout=180)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR:", err[-1200:].encode("ascii", "replace").decode())
    c.close()


if __name__ == "__main__":
    main()
