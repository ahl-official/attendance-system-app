"""Deploy iclock path + verify VPS listens for device cloud push."""
from __future__ import annotations

import io
import os
import tarfile
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import paramiko
import requests

PASS = os.environ["VPS_PASS"]
HOST = "103.204.169.245"
ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
REMOTE = "/opt/salary-box-app"
SN = "AYTD26044332"

FILES = [
    "backend/routers/iclock.py",
    "backend/utils/raw_attendance_sheet.py",
    "backend/utils/scanner_parse.py",
    "backend/utils/scanner_user_cache.py",
    "backend/utils/scanner_auto_map.py",
]


def ssh() -> paramiko.SSHClient:
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=25)
    return c


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 120) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    return (out + ("\n" + err if err.strip() else "")).strip()


def deploy(c: paramiko.SSHClient) -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in FILES:
            p = ROOT / f
            if p.exists():
                tar.add(p, arcname=f)
    data = buf.getvalue()
    sftp = c.open_sftp()
    with sftp.file("/tmp/rawfix.tgz", "wb") as f:
        f.write(data)
    sftp.close()
    print(run(c, f"""
set -e
tar -xzf /tmp/rawfix.tgz -C {REMOTE}
systemctl restart salarybox-app || true
sleep 2
systemctl is-active salarybox-app || true
ss -lntp | grep -E ':8000|:8002|uvicorn|python' || true
"""))


def find_listen(c: paramiko.SSHClient) -> str:
    out = run(c, """
systemctl cat salarybox-app 2>/dev/null | sed -n '1,80p'
echo '===='
ss -lntp
echo '===='
ls /etc/nginx/sites-enabled /etc/nginx/conf.d 2>/dev/null || true
echo '===='
grep -REn '8000|8002|salary|iclock|proxy_pass|listen' /etc/nginx/sites-enabled /etc/nginx/conf.d /etc/nginx/nginx.conf 2>/dev/null | head -60 || true
""")
    print(out)
    return out


def ensure_public_iclock(c: paramiko.SSHClient) -> None:
    """Make sure /iclock is served on :8002 publicly."""
    # Discover unit ExecStart
    unit = run(c, "systemctl cat salarybox-app")
    print("--- unit ---")
    print(unit[:1500])

    # Health from outside is checked by caller; here fix local listen if needed
    ports = run(c, "ss -lntp | grep -E '8000|8002' || true")
    print("--- ports ---")
    print(ports)

    if ":8000" not in ports and ":8002" in ports:
        # App may already bind 8002 via uvicorn
        return

    if ":8000" not in ports:
        # Try start / check journal
        print(run(c, "journalctl -u salarybox-app -n 40 --no-pager"))


def post_test_attlog() -> str:
    ist = ZoneInfo("Asia/Kolkata")
    ts = datetime.now(ist).strftime("%Y-%m-%d %H:%M:%S")
    # ZK ATTLOG tab-separated: PIN TIME status punch verify ...
    body = f"9999\t{ts}\t0\t1\t0\t0\t0\t0\t0\t0\t0\n"
    url = f"http://{HOST}:8002/iclock/cdata?SN={SN}&table=ATTLOG"
    r = requests.post(url, data=body.encode("utf-8"), headers={"Content-Type": "text/plain"}, timeout=30)
    print(f"ATTLOG test POST status={r.status_code} body={r.text[:200]!r} ts={ts}")
    return ts


def read_settings_event() -> None:
    # Use local service account via gspread in sibling module path
    import sys
    sys.path.insert(0, str(ROOT / "bridge" / "aiface_web_sheets"))
    from dotenv import load_dotenv
    load_dotenv(ROOT / "bridge" / "aiface_web_sheets" / ".env")
    from aiface_web_to_sheets import Settings
    import gspread
    from google.oauth2.service_account import Credentials

    s = Settings.from_env()
    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_file(str(s.service_account_json), scopes=scopes)
    gc = gspread.authorize(creds)
    ss = gc.open_by_key(s.spreadsheet_id)
    settings = {r[0]: (r[1] if len(r) > 1 else "") for r in ss.worksheet("settings").get_all_values() if r}
    for k in ("last_scanner_sync", "last_scanner_device_event", "last_scanner_error"):
        print(f"{k}={settings.get(k, '')[:400]}")
    raw = ss.worksheet("Raw_Attendance").get_all_values()
    print("raw_last_rows:")
    for row in raw[-3:]:
        print(" ", row[:7])


def main() -> None:
    c = ssh()
    try:
        deploy(c)
        find_listen(c)
        ensure_public_iclock(c)
    finally:
        c.close()

    # Wait for restart
    time.sleep(2)
    h = requests.get(f"http://{HOST}:8002/api/health", timeout=20)
    print("public health", h.status_code, h.text[:180])
    g = requests.get(f"http://{HOST}:8002/iclock/getrequest?SN={SN}", timeout=20)
    print("getrequest", g.status_code, g.text[:80])
    opt = requests.get(f"http://{HOST}:8002/iclock/cdata?SN={SN}&options=all", timeout=20)
    print("options", opt.status_code, opt.text[:120].replace("\r", "\\r"))

    ts = post_test_attlog()
    time.sleep(3)
    read_settings_event()
    print("TEST_TS", ts)


if __name__ == "__main__":
    main()
