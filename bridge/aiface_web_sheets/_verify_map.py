import os
import time
import paramiko

PASS = os.environ["VPS_PASS"]
SECRET = os.environ.get("MAP_RAW_SECRET", "")

c = paramiko.SSHClient()
c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
c.connect("103.204.169.245", username="root", password=PASS, timeout=20)
time.sleep(2)
cmds = [
    "systemctl is-active salarybox-app",
    f'curl -sS -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8002/api/attendance/map-raw-internal',
    "systemctl show salarybox-map-raw.timer -p RemainingUSec --no-pager",
]
for cmd in cmds:
    _, o, e = c.exec_command(cmd, timeout=60)
    print(cmd[:60], "=>", o.read().decode("utf-8", "replace").strip()[:300])
c.close()
