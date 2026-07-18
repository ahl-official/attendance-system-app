"""Install / update Windows Task Scheduler job for the LAN AiFace bridge."""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = ROOT / ".venv" / "Scripts" / "python.exe"
SCRIPT = ROOT / "aiface_web_to_sheets.py"
TASK = "SalaryBoxLanScannerBridge"
WRAPPER = ROOT / "run_lan_bridge.cmd"

WRAPPER.write_text(
    f"""@echo off
cd /d "{ROOT}"
"{PY}" "{SCRIPT}" >> "{ROOT / 'sync_stdout.log'}" 2>> "{ROOT / 'sync_stderr.log'}"
""",
    encoding="utf-8",
)

# Remove old task if present, then create at logon + restart every hour if exited.
subprocess.run(["schtasks", "/Delete", "/TN", TASK, "/F"], check=False, capture_output=True)

# Run at user logon, highest privileges not required.
create = subprocess.run(
    [
        "schtasks",
        "/Create",
        "/TN",
        TASK,
        "/TR",
        str(WRAPPER),
        "/SC",
        "ONLOGON",
        "/RL",
        "LIMITED",
        "/F",
    ],
    capture_output=True,
    text=True,
)
print(create.stdout or create.stderr)

# Also create a watcher that starts the bridge every 5 minutes if not running.
WATCH = "SalaryBoxLanScannerBridgeWatch"
WATCH_PS1 = ROOT / "watch_lan_bridge.ps1"
WATCH_PS1.write_text(
    f"""$ErrorActionPreference = 'SilentlyContinue'
$running = Get-CimInstance Win32_Process -Filter "name='python.exe'" |
  Where-Object {{ $_.CommandLine -like '*aiface_web_to_sheets.py*' }}
if (-not $running) {{
  Start-Process -FilePath '{PY}' -ArgumentList '"{SCRIPT}"' -WorkingDirectory '{ROOT}' -WindowStyle Hidden
}}
""",
    encoding="utf-8",
)
subprocess.run(["schtasks", "/Delete", "/TN", WATCH, "/F"], check=False, capture_output=True)
watch_create = subprocess.run(
    [
        "schtasks",
        "/Create",
        "/TN",
        WATCH,
        "/TR",
        f"powershell.exe -NoProfile -ExecutionPolicy Bypass -File \"{WATCH_PS1}\"",
        "/SC",
        "MINUTE",
        "/MO",
        "5",
        "/RL",
        "LIMITED",
        "/F",
    ],
    capture_output=True,
    text=True,
)
print(watch_create.stdout or watch_create.stderr)
print("installed", TASK, "and", WATCH)
print("wrapper", WRAPPER)
