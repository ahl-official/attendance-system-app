"""Restore silent forever sync, disable flashing once-task, ease quota, remap."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import paramiko

ROOT = Path(__file__).resolve().parent
HOST = "103.204.169.245"
PASS = os.environ["VPS_PASS"]
SECRET = os.environ.get("MAP_RAW_SECRET", "")
PS1 = str(ROOT / "run_forever_hidden.ps1")
PY = str(ROOT / ".venv" / "Scripts" / "python.exe")


def run(cmd: list[str] | str, shell: bool = False) -> str:
    r = subprocess.run(
        cmd,
        shell=shell,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    print(out.encode("ascii", "replace").decode())
    return out


def main() -> None:
    # Stop flashing / orphan processes
    run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            r"""
Get-CimInstance Win32_Process | Where-Object {
  $_.CommandLine -match 'aiface_web_to_sheets|run_forever|run_once_sync|run_forever_hidden'
} | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
""",
        ]
    )

    # Disable the 5-min CMD-flashing task (do not delete if ACL blocks)
    run(["schtasks", "/Change", "/TN", "SalaryBoxAiFaceSyncOnce", "/DISABLE"])

    # Recreate forever task with schtasks (often works when Register-ScheduledTask ACL fails)
    tr = (
        f'powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "{PS1}"'
    )
    run(
        [
            "schtasks",
            "/Create",
            "/TN",
            "SalaryBoxAiFaceSync",
            "/TR",
            tr,
            "/SC",
            "ONLOGON",
            "/RL",
            "LIMITED",
            "/F",
        ]
    )
    # Hidden + restart friendly settings via PowerShell (best-effort)
    run(
        [
            "powershell",
            "-NoProfile",
            "-Command",
            r"""
$t = Get-ScheduledTask -TaskName 'SalaryBoxAiFaceSync' -ErrorAction SilentlyContinue
if ($t) {
  $s = $t.Settings
  $s.Hidden = $true
  $s.AllowStartIfOnBatteries = $true
  $s.DontStopIfGoingOnBatteries = $true
  $s.ExecutionTimeLimit = 'PT0S'
  $s.MultipleInstances = 'IgnoreNew'
  Set-ScheduledTask -TaskName 'SalaryBoxAiFaceSync' -Settings $s | Out-Null
}
""",
        ]
    )
    run(["schtasks", "/Run", "/TN", "SalaryBoxAiFaceSync"])
    time.sleep(4)
    run(["schtasks", "/Query", "/TN", "SalaryBoxAiFaceSync", "/FO", "LIST", "/V"])

    # Ease VPS map timer to 3 min + deploy lighter cache invalidation
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=20)
    sftp = c.open_sftp()
    local = ROOT.parents[1] / "backend" / "utils" / "map_raw_attendance.py"
    sftp.put(str(local), "/opt/salary-box-app/backend/utils/map_raw_attendance.py")
    sftp.close()
    remote = f"""
set -e
cat > /etc/systemd/system/salarybox-map-raw.timer <<'EOF'
[Unit]
Description=Run Raw to attendance map every 3 minutes on VPS

[Timer]
OnBootSec=1min
OnUnitActiveSec=3min
AccuracySec=15s
Unit=salarybox-map-raw.service

[Install]
WantedBy=timers.target
EOF
systemctl daemon-reload
systemctl restart salarybox-app
systemctl restart salarybox-map-raw.timer
sleep 4
systemctl is-active salarybox-app
# wait for sheets quota window then map
sleep 25
curl -sS -X POST -H "X-Map-Secret: {SECRET}" http://127.0.0.1:8000/api/attendance/map-raw-internal
echo
"""
    _, o, e = c.exec_command(remote, timeout=120)
    print(o.read().decode("utf-8", "replace").encode("ascii", "replace").decode())
    err = e.read().decode("utf-8", "replace")
    if err.strip():
        print("ERR", err.encode("ascii", "replace").decode()[-600:])
    c.close()

    print("local tasks:")
    run(["schtasks", "/Query", "/TN", "SalaryBoxAiFaceSyncOnce", "/FO", "LIST"])
    run(["schtasks", "/Query", "/TN", "SalaryBoxAiFaceSync", "/FO", "LIST"])


if __name__ == "__main__":
    main()
