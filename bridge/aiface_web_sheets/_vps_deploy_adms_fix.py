"""Deploy fixed ADMS iclock.py and wait until healthy."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
LOCAL = Path(
    r"c:\Users\HP\Desktop\attendance system app\attendance-app\backend\routers\iclock.py"
)


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    sftp = c.open_sftp()
    sftp.put(str(LOCAL), "/opt/salary-box-app/backend/routers/iclock.py")
    sftp.close()

    def run(cmd: str, timeout: int = 120) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")

    print(run("systemctl restart salarybox-app"))
    for i in range(15):
        out = run("curl -sS -m 2 http://127.0.0.1:8000/api/health || true")
        if '"status":"ok"' in out:
            print("READY", i, out[:80])
            break
        print("WAIT", i)
        time.sleep(2)
    else:
        print(run("journalctl -u salarybox-app -n 20 --no-pager"))

    print("--- getrequest ---")
    print(repr(run("curl -sS -m 5 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'")))
    print("--- options head ---")
    print(run("curl -sS -m 5 'http://127.0.0.1:8002/iclock/cdata?SN=AYTD26044332&options=all' | head -6"))
    c.close()

    g = requests.get(f"http://{HOST}:8002/iclock/getrequest?SN=AYTD26044332", timeout=20)
    print("public getrequest", g.status_code, repr(g.text))


if __name__ == "__main__":
    main()
