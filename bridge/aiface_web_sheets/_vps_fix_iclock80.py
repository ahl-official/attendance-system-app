"""Inject /iclock into call-audit :80 nginx; deploy iclock.py; wait healthy."""
from __future__ import annotations

import os
import time
from pathlib import Path

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
LOCAL_ICLOCK = Path(
    r"c:\Users\HP\Desktop\attendance system app\attendance-app\backend\routers\iclock.py"
)


def main() -> None:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)

    def run(cmd: str, timeout: int = 180) -> str:
        _, o, e = c.exec_command(cmd, timeout=timeout)
        return (o.read() + e.read()).decode("utf-8", "replace").encode("ascii", "replace").decode("ascii")

    sftp = c.open_sftp()
    sftp.put(str(LOCAL_ICLOCK), "/opt/salary-box-app/backend/routers/iclock.py")
    sftp.close()

    # Python remote inject into call-audit conf
    inject = r'''
from pathlib import Path
p = Path("/etc/nginx/sites-enabled/call-audit")
text = p.read_text()
# remove broken conf.d if any
Path("/etc/nginx/conf.d/salarybox-iclock80.conf").unlink(missing_ok=True)
snippet = """
    # Salary Box AiFace ADMS push (do not remove)
    location /iclock/ {
        proxy_pass http://127.0.0.1:8000/iclock/;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 120s;
        client_max_body_size 20m;
    }
"""
if "location /iclock" in text:
    print("iclock location already present")
else:
    # Prefer insert inside the listen-80 server block
    marker = "listen 80"
    idx = text.find(marker)
    if idx < 0:
        raise SystemExit("no listen 80")
    # find opening brace of that server
    server_idx = text.rfind("server", 0, idx)
    brace = text.find("{", server_idx)
    text = text[: brace + 1] + snippet + text[brace + 1 :]
    p.write_text(text)
    print("injected into call-audit")
print("ok")
'''
    sftp = c.open_sftp()
    with sftp.file("/tmp/inject_iclock.py", "w") as f:
        f.write(inject)
    sftp.close()

    print(
        run(
            r"""
python3 /tmp/inject_iclock.py
nginx -t
systemctl reload nginx
systemctl restart salarybox-app
for i in $(seq 1 15); do
  if curl -sS -m 2 http://127.0.0.1:8000/api/health >/dev/null 2>&1; then
    echo READY_$i
    break
  fi
  echo WAIT_$i
  sleep 2
done
echo '--- getrequest 8000 ---'
curl -sS -m 5 'http://127.0.0.1:8000/iclock/getrequest?SN=AYTD26044332'; echo
echo '--- getrequest 8002 ---'
curl -sS -m 5 'http://127.0.0.1:8002/iclock/getrequest?SN=AYTD26044332'; echo
echo '--- getrequest 80 ---'
curl -sS -m 5 'http://127.0.0.1/iclock/getrequest?SN=AYTD26044332'; echo
"""
        )
    )
    c.close()

    time.sleep(1)
    for label, url in [
        ("8002", f"http://{HOST}:8002/iclock/getrequest?SN=AYTD26044332"),
        ("80", f"http://{HOST}/iclock/getrequest?SN=AYTD26044332"),
    ]:
        try:
            r = requests.get(url, timeout=20)
            print(label, r.status_code, repr(r.text[:100]))
        except Exception as exc:
            print(label, "ERR", exc)


if __name__ == "__main__":
    main()
