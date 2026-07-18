"""Install the lightweight Cloudflare tunnel + VPS watchdog at Windows logon."""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TUNNEL_BAT = ROOT / "run_cloudflare_tunnel_service.bat"
WATCHDOG_BAT = ROOT / "run_tunnel_watchdog.bat"
STACK_BAT = ROOT / "start_cloudflare_tunnel_stack.cmd"
SSH_KEY = ROOT / "vps_tunnel_watchdog_ed25519"
STARTUP_ENTRY = (
    Path.home()
    / "AppData/Roaming/Microsoft/Windows/Start Menu/Programs/Startup"
    / "SalaryBoxCloudflareTunnel.cmd"
)

TUNNEL_TASK = "SalaryBoxCloudflareTunnel"
WATCHDOG_TASK = "SalaryBoxTunnelWatchdog"
OLD_BRIDGE_TASKS = (
    "SalaryBoxLanScannerBridge",
    "SalaryBoxLanScannerBridgeWatch",
    "SalaryBoxAiFaceSync",
    "SalaryBoxAiFaceSyncOnce",
    "SalaryBoxScannerSync",
)


def run(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(args, capture_output=True, text=True, check=False)


def disable_old_bridge() -> None:
    # Stop the Python LAN puller; the VPS will pull through Cloudflare instead.
    command = (
        "Get-CimInstance Win32_Process -Filter \"name='python.exe'\" | "
        "Where-Object { $_.CommandLine -like '*aiface_web_to_sheets.py*' } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"
    )
    run(["powershell.exe", "-NoProfile", "-Command", command])

    for task in OLD_BRIDGE_TASKS:
        run(["schtasks", "/End", "/TN", task])
        run(["schtasks", "/Change", "/TN", task, "/Disable"])


def install_task(name: str, batch_file: Path) -> None:
    run(["schtasks", "/End", "/TN", name])
    run(["schtasks", "/Delete", "/TN", name, "/F"])
    action = f'cmd.exe /c "{batch_file}"'
    result = run(
        [
            "schtasks",
            "/Create",
            "/TN",
            name,
            "/TR",
            action,
            "/SC",
            "ONLOGON",
            "/RL",
            "LIMITED",
            "/F",
        ]
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr or result.stdout)


def main() -> None:
    for path in (TUNNEL_BAT, WATCHDOG_BAT, STACK_BAT, SSH_KEY):
        if not path.exists():
            raise SystemExit(f"Missing required file: {path}")

    disable_old_bridge()
    try:
        install_task(TUNNEL_TASK, TUNNEL_BAT)
        install_task(WATCHDOG_TASK, WATCHDOG_BAT)
    except RuntimeError as exc:
        # Some existing tasks are owned by an elevated account and cannot be
        # replaced from a normal desktop session. Per-user Startup is enough.
        STARTUP_ENTRY.write_text(
            f'@echo off\ncall "{STACK_BAT}"\n',
            encoding="utf-8",
        )
        print("Task Scheduler unavailable; installed Startup entry:", STARTUP_ENTRY)
        print("Task Scheduler error:", exc)
        subprocess.Popen(
            ["cmd.exe", "/c", str(STACK_BAT)],
            cwd=ROOT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        return

    for task in (TUNNEL_TASK, WATCHDOG_TASK):
        result = run(["schtasks", "/Run", "/TN", task])
        print(task, (result.stdout or result.stderr).strip())


if __name__ == "__main__":
    main()
