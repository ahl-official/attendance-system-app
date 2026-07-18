"""Diagnose scanner raw→attendance mapping on VPS."""
from __future__ import annotations

import os
from pathlib import Path

import paramiko

ROOT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app")
HOST = "103.204.169.245"


def load_pass() -> str:
    env_path = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    pw = os.environ.get("VPS_PASS", "").strip()
    if pw:
        return pw
    raise SystemExit("Set VPS_PASS")


def load_secret() -> str:
    env_path = ROOT / "bridge" / "aiface_web_sheets" / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith("MAP_RAW_SECRET="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return os.environ.get("MAP_RAW_SECRET", "").strip()


def run(c: paramiko.SSHClient, cmd: str, timeout: int = 60) -> str:
    _, o, e = c.exec_command(cmd, timeout=timeout)
    out = o.read().decode("utf-8", "replace")
    err = e.read().decode("utf-8", "replace")
    return (out + (("\nERR:\n" + err) if err.strip() else "")).strip()


def main() -> None:
    secret = load_secret()
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=load_pass(), timeout=25)

    cmds = [
        "systemctl is-active salarybox-app salarybox-map-raw.timer salarybox-map-raw.service 2>&1; true",
        "systemctl list-timers salarybox-map-raw.timer --no-pager 2>&1 | head -5",
        "systemctl cat salarybox-map-raw.service 2>&1 | head -40",
        "systemctl cat salarybox-map-raw.timer 2>&1 | head -20",
        "journalctl -u salarybox-map-raw.service -n 40 --no-pager 2>&1",
        "journalctl -u salarybox-app -n 30 --no-pager 2>&1 | grep -iE 'map|raw|iclock|error|traceback' || true",
        "curl -sS -m 10 http://127.0.0.1:8000/api/health; echo",
        "curl -sS -m 10 -o /tmp/map8000.json -w 'http8000:%{http_code}\\n' "
        f'-X POST -H "X-Map-Secret: {secret}" http://127.0.0.1:8000/api/attendance/map-raw-internal; '
        "head -c 500 /tmp/map8000.json; echo",
        "curl -sS -m 10 -o /tmp/map8002.json -w 'http8002:%{http_code}\\n' "
        f'-X POST -H "X-Map-Secret: {secret}" http://127.0.0.1:8002/api/attendance/map-raw-internal; '
        "head -c 500 /tmp/map8002.json; echo",
        "ls -la /opt/salary-box-app/backend/utils/map_raw_attendance.py 2>&1; "
        "grep -n 'map_pending\\|def map' /opt/salary-box-app/backend/utils/map_raw_attendance.py | head -10",
    ]
    for cmd in cmds:
        print("\n====", cmd[:90], "====")
        print(run(c, cmd, timeout=90)[-2000:])
    c.close()


if __name__ == "__main__":
    main()
