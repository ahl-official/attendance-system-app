"""Fix silent sync task + catch up VPS map. Run from bridge folder."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import paramiko

ROOT = Path(__file__).resolve().parent
HOST = "103.204.169.245"
PASS = os.environ["VPS_PASS"]
SECRET = os.environ.get("MAP_RAW_SECRET", "")
PS1 = str(ROOT / "run_forever_hidden.ps1")


def ps(cmd: str) -> str:
    r = subprocess.run(
        ["powershell", "-NoProfile", "-Command", cmd],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out = (r.stdout or "") + (r.stderr or "")
    print(out.encode("ascii", "replace").decode())
    return out


def main() -> int:
    # Kill old visible sync processes
    ps(
        r"""
Get-CimInstance Win32_Process | Where-Object {
  $_.CommandLine -match 'aiface_web_to_sheets|run_forever|run_once_sync'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
Unregister-ScheduledTask -TaskName 'SalaryBoxAiFaceSyncOnce' -Confirm:$false -ErrorAction SilentlyContinue
Stop-ScheduledTask -TaskName 'SalaryBoxAiFaceSync' -ErrorAction SilentlyContinue
Start-Sleep 2
"""
    )

    # Register hidden forever task (no CMD flash)
    ps(
        f"""
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{PS1}"' -WorkingDirectory '{ROOT}'
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -Hidden
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Unregister-ScheduledTask -TaskName 'SalaryBoxAiFaceSync' -Confirm:$false -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName 'SalaryBoxAiFaceSync' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Description 'Silent AiFace Raw sync; VPS maps attendance' | Out-Null
Start-ScheduledTask -TaskName 'SalaryBoxAiFaceSync'
Start-Sleep 4
Get-ScheduledTask -TaskName 'SalaryBoxAiFaceSync' | Select-Object TaskName, State | Format-List
Get-ScheduledTask -TaskName 'SalaryBoxAiFaceSyncOnce' -ErrorAction SilentlyContinue | Select-Object TaskName, State
"""
    )

    # Catch-up map on VPS now
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=20)
    _, o, e = c.exec_command(
        f'curl -sS -X POST -H "X-Map-Secret: {SECRET}" '
        "http://127.0.0.1:8002/api/attendance/map-raw-internal",
        timeout=90,
    )
    print("VPS map:", o.read().decode("utf-8", "replace").strip())
    err = e.read().decode("utf-8", "replace").strip()
    if err:
        print("VPS err:", err[-400:])
    c.close()

    # Pull once (hidden) then trigger is inside script
    py = ROOT / ".venv" / "Scripts" / "python.exe"
    r = subprocess.run(
        [str(py), str(ROOT / "aiface_web_to_sheets.py"), "--once"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    print((r.stdout or "")[-500:])
    print((r.stderr or "")[-500:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
