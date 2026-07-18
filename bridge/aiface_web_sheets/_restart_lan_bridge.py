"""Kill old LAN bridge processes and start one clean instance."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = ROOT / ".venv" / "Scripts" / "python.exe"
SCRIPT = ROOT / "aiface_web_to_sheets.py"

subprocess.run(
    [
        "powershell",
        "-NoProfile",
        "-Command",
        "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | "
        "Where-Object { $_.CommandLine -like '*aiface_web_to_sheets.py*' } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -EA SilentlyContinue; "
        "'killed ' + $_.ProcessId }",
    ],
    check=False,
)
time.sleep(2)

stdout = open(ROOT / "sync_stdout.log", "a", encoding="utf-8")
stderr = open(ROOT / "sync_stderr.log", "a", encoding="utf-8")
# Reset live baseline so first cycle after restart only tracks NEW punches
# (history already caught up by _catchup_today_lan.py).
state_db = ROOT / "aiface_live_count_state.db"
# Keep sent-id table; only clear last_total_count so baseline re-seeds from current device count.
if state_db.exists():
    import sqlite3

    con = sqlite3.connect(str(state_db))
    con.execute("DELETE FROM settings WHERE key = 'last_total_count'")
    con.commit()
    con.close()
    print("cleared last_total_count for fresh live baseline")

env = os.environ.copy()
env["VPS_MAP_URL"] = "http://103.204.169.245:8002"
proc = subprocess.Popen(
    [str(PY), str(SCRIPT)],
    cwd=str(ROOT),
    env=env,
    stdout=stdout,
    stderr=stderr,
    creationflags=0x00000008 | 0x00000200,
)
print("started", proc.pid)
time.sleep(3)
print("poll", proc.poll())
