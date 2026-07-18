from pathlib import Path
import subprocess, time, os

ROOT = Path(__file__).resolve().parent
py = str(ROOT / ".venv" / "Scripts" / "python.exe")
script = str(ROOT / "aiface_web_to_sheets.py")

# kill duplicates
subprocess.run([
    "powershell", "-NoProfile", "-Command",
    "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | "
    "Where-Object { $_.CommandLine -like '*aiface_web_to_sheets.py*' } | "
    "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -EA SilentlyContinue; 'killed '+$_.ProcessId }"
], check=False)
time.sleep(2)

stdout = open(ROOT / "sync_stdout.log", "a", encoding="utf-8")
stderr = open(ROOT / "sync_stderr.log", "a", encoding="utf-8")
env = os.environ.copy()
env["VPS_MAP_URL"] = "http://103.204.169.245:8002"
proc = subprocess.Popen(
    [py, script],
    cwd=str(ROOT),
    env=env,
    stdout=stdout,
    stderr=stderr,
    creationflags=0x00000008 | 0x00000200,  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
)
print("started", proc.pid)
time.sleep(2)
print("poll", proc.poll())
