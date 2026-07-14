import io
import os
import tarfile
from pathlib import Path

import paramiko

PASS = os.environ["VPS_PASS"]
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
buf = io.BytesIO()
files = [
    "backend/routers/iclock.py",
    "backend/utils/raw_attendance_sheet.py",
    "backend/utils/scanner_parse.py",
    "backend/utils/scanner_user_cache.py",
    "backend/utils/scanner_auto_map.py",
]
with tarfile.open(fileobj=buf, mode="w:gz") as tar:
    for f in files:
        p = ROOT / f
        if p.exists():
            tar.add(p, arcname=f)
data = buf.getvalue()

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("103.204.169.245", username="root", password=PASS, timeout=20)
sftp = c.open_sftp()
with sftp.file("/tmp/rawfix.tgz", "wb") as f:
    f.write(data)
sftp.close()
cmd = """
set -e
tar -xzf /tmp/rawfix.tgz -C /opt/salary-box-app
systemctl restart salarybox-app
sleep 2
systemctl is-active salarybox-app
curl -sS 'http://127.0.0.1:8000/iclock/cdata?SN=AYTD26044332&options=all' | head -3
"""
_, o, e = c.exec_command(cmd, timeout=120)
print(o.read().decode("utf-8", "replace"))
err = e.read().decode("utf-8", "replace")
if err:
    print(err[-800:])
c.close()
print("done")
