"""Restart a single LAN bridge process with logging."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VENV_PY = ROOT / ".venv" / "Scripts" / "python.exe"
SCRIPT = ROOT / "aiface_web_to_sheets.py"
STDOUT = ROOT / "sync_stdout.log"
STDERR = ROOT / "sync_stderr.log"
BOOT = ROOT / "sync_boot.log"


def kill_bridges() -> None:
    # Kill only aiface_web_to_sheets.py processes
    cmd = [
        "powershell",
        "-NoProfile",
        "-Command",
        (
            "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | "
            "Where-Object { $_.CommandLine -like '*aiface_web_to_sheets.py*' } | "
            "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; "
            "Write-Output ('killed ' + $_.ProcessId) }"
        ),
    ]
    subprocess.run(cmd, check=False)


def main() -> None:
    kill_bridges()
    time.sleep(2)
    BOOT.write_text(
        BOOT.read_text(encoding="utf-8", errors="replace")
        + f"\n{time.strftime('%Y-%m-%d %H:%M:%S')} restart root={ROOT}\n",
        encoding="utf-8",
    )
    env = os.environ.copy()
    # Ensure map hits uvicorn directly (avoid nginx quirks)
    env.setdefault("VPS_MAP_URL", "http://103.204.169.245:8002")
    stdout = open(STDOUT, "a", encoding="utf-8")
    stderr = open(STDERR, "a", encoding="utf-8")
    proc = subprocess.Popen(
        [str(VENV_PY), str(SCRIPT)],
        cwd=str(ROOT),
        env=env,
        stdout=stdout,
        stderr=stderr,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS,
    )
    print(f"started pid={proc.pid}")
    time.sleep(3)
    # verify still alive
    alive = proc.poll() is None
    print(f"alive={alive}")
    if not alive:
        print(STDERR.read_text(encoding="utf-8", errors="replace")[-1500:])


if __name__ == "__main__":
    main()
