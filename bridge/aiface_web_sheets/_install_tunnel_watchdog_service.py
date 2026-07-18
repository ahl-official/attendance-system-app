"""Install SalaryBoxTunnelWatchdog as a Windows Service via NSSM.

Requires Administrator PowerShell.

What it does:
1. Ensures vps_tunnel_watchdog_ed25519 exists (creates if missing)
2. Installs the public key on the VPS (uses VPS_PASS once if key not yet authorized)
3. Downloads NSSM into .\\nssm\\ if needed
4. Creates/updates Windows Service SalaryBoxTunnelWatchdog (Automatic, LocalSystem)
5. Stops old logon tasks / startup shortcuts that conflict
6. Starts the service and runs one immediate sync
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

DIR = Path(__file__).resolve().parent
PYTHON = DIR / ".venv" / "Scripts" / "python.exe"
WATCHDOG = DIR / "_tunnel_url_watchdog.py"
KEY = DIR / "vps_tunnel_watchdog_ed25519"
PUB = DIR / "vps_tunnel_watchdog_ed25519.pub"
NSSM_DIR = DIR / "nssm"
NSSM = NSSM_DIR / "nssm.exe"
SERVICE = "SalaryBoxTunnelWatchdog"
HOST = "103.204.169.245"
PASS = os.environ.get("VPS_PASS", "")


def run(cmd: list[str] | str, check: bool = True, shell: bool = False) -> subprocess.CompletedProcess:
    print("+", cmd if isinstance(cmd, str) else " ".join(cmd))
    return subprocess.run(
        cmd,
        cwd=str(DIR),
        check=check,
        shell=shell,
        text=True,
        capture_output=True,
    )


def ensure_admin() -> None:
    import ctypes

    if ctypes.windll.shell32.IsUserAnAdmin() == 0:
        raise SystemExit("Run this installer from an elevated (Administrator) PowerShell.")


def ensure_python() -> None:
    if not PYTHON.is_file():
        raise SystemExit(f"Missing venv python: {PYTHON}")
    if not WATCHDOG.is_file():
        raise SystemExit(f"Missing watchdog: {WATCHDOG}")


def ensure_ssh_key() -> None:
    if KEY.is_file() and PUB.is_file():
        print("SSH key already present")
        return
    print("Generating ed25519 key for VPS watchdog…")
    run(
        [
            "ssh-keygen",
            "-q",
            "-t",
            "ed25519",
            "-f",
            str(KEY),
            "-N",
            "",
            "-C",
            "salarybox-tunnel-watchdog",
        ]
    )


def install_pubkey_on_vps() -> None:
    """Idempotently append pubkey to root authorized_keys."""
    pub = PUB.read_text(encoding="utf-8").strip()
    # Prefer key auth; fall back to password once.
    test = subprocess.run(
        [
            "ssh",
            "-i",
            str(KEY),
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=accept-new",
            "-o",
            "ConnectTimeout=12",
            f"root@{HOST}",
            "echo KEY_OK",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if "KEY_OK" in (test.stdout or ""):
        print("SSH key auth already works")
        # Still ensure this pubkey is present (idempotent)
        subprocess.run(
            [
                "ssh",
                "-i",
                str(KEY),
                "-o",
                "BatchMode=yes",
                "-o",
                "StrictHostKeyChecking=accept-new",
                f"root@{HOST}",
                (
                    "umask 077; mkdir -p /root/.ssh; touch /root/.ssh/authorized_keys; "
                    f"grep -qxF '{pub}' /root/.ssh/authorized_keys || "
                    f"echo '{pub}' >> /root/.ssh/authorized_keys; "
                    "chmod 600 /root/.ssh/authorized_keys; echo PUB_OK"
                ),
            ],
            check=False,
        )
        return

    if not PASS:
        # Try loading from _vps_deploy_pull_sync if present (local only)
        try:
            sys.path.insert(0, str(DIR))
            from _vps_deploy_pull_sync import PASS as DEPLOY_PASS  # type: ignore

            password = DEPLOY_PASS
        except Exception as exc:  # noqa: BLE001
            raise SystemExit(
                "Key not authorized on VPS yet. Set VPS_PASS once and re-run, "
                f"or manually install {PUB.name}. ({exc})"
            ) from exc
    else:
        password = PASS

    import paramiko

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(HOST, username="root", password=password, timeout=25)
    cmd = (
        "umask 077; mkdir -p /root/.ssh; touch /root/.ssh/authorized_keys; "
        f"grep -qxF '{pub}' /root/.ssh/authorized_keys || "
        f"echo '{pub}' >> /root/.ssh/authorized_keys; "
        "chmod 600 /root/.ssh/authorized_keys; echo PUB_INSTALLED"
    )
    _, o, e = client.exec_command(cmd, timeout=30)
    out = (o.read() + e.read()).decode("utf-8", "replace")
    client.close()
    print(out.strip())
    verify = subprocess.run(
        [
            "ssh",
            "-i",
            str(KEY),
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=accept-new",
            f"root@{HOST}",
            "echo KEY_OK",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if "KEY_OK" not in (verify.stdout or ""):
        raise SystemExit("SSH key still not working after install")
    print("SSH key auth verified")


def ensure_nssm() -> None:
    if NSSM.is_file():
        print(f"NSSM present: {NSSM}")
        return
    NSSM_DIR.mkdir(parents=True, exist_ok=True)
    url = "https://nssm.cc/release/nssm-2.24.zip"
    print(f"Downloading NSSM from {url} …")
    with tempfile.TemporaryDirectory() as tmp:
        zpath = Path(tmp) / "nssm.zip"
        urllib.request.urlretrieve(url, zpath)
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(tmp)
        # Prefer win64/nssm.exe
        candidates = list(Path(tmp).rglob("win64/nssm.exe"))
        if not candidates:
            candidates = list(Path(tmp).rglob("nssm.exe"))
        if not candidates:
            raise SystemExit("nssm.exe not found inside zip")
        shutil.copy2(candidates[0], NSSM)
    print(f"Installed {NSSM}")


def stop_conflicts() -> None:
    for task in (
        "SalaryBoxTunnelWatchdog",
        "SalaryBoxCloudflareTunnel",
        "SalaryBoxCloudflareTunnelStack",
    ):
        subprocess.run(
            ["schtasks", "/End", "/TN", task],
            capture_output=True,
            check=False,
        )
        subprocess.run(
            ["schtasks", "/Delete", "/TN", task, "/F"],
            capture_output=True,
            check=False,
        )
    startup = (
        Path(os.environ["APPDATA"])
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
        / "Startup"
        / "SalaryBoxCloudflareTunnel.cmd"
    )
    if startup.is_file():
        startup.unlink()
        print(f"Removed {startup}")


def write_wrapper() -> Path:
    """NSSM mishandles AppParameters with spaces; use a space-free cmd wrapper."""
    wrap_dir = Path(r"C:\ProgramData\SalaryBox")
    wrap_dir.mkdir(parents=True, exist_ok=True)
    wrap = wrap_dir / "run_tunnel_watchdog.cmd"
    wrap.write_text(
        "\r\n".join(
            [
                "@echo off",
                f'cd /d "{DIR}"',
                f'"{PYTHON}" "{WATCHDOG}"',
                "",
            ]
        ),
        encoding="ascii",
    )
    print(f"Wrote wrapper {wrap}")
    return wrap


def install_service() -> None:
    wrap = write_wrapper()
    # Remove existing service if present
    exists = subprocess.run(
        ["sc.exe", "query", SERVICE], capture_output=True, text=True, check=False
    )
    if exists.returncode == 0:
        print(f"Removing existing service {SERVICE}…")
        subprocess.run([str(NSSM), "stop", SERVICE], check=False)
        subprocess.run([str(NSSM), "remove", SERVICE, "confirm"], check=False)

    # cmd.exe + space-free wrapper avoids NSSM splitting paths on spaces.
    run([str(NSSM), "install", SERVICE, r"C:\Windows\System32\cmd.exe"])
    run([str(NSSM), "set", SERVICE, "AppParameters", f'/c "{wrap}"'])
    run([str(NSSM), "set", SERVICE, "AppDirectory", str(DIR)])
    run([str(NSSM), "set", SERVICE, "DisplayName", "SalaryBox Tunnel URL Watchdog"])
    run(
        [
            str(NSSM),
            "set",
            SERVICE,
            "Description",
            "Syncs Cloudflare Quick Tunnel URL to VPS salarybox-aiface-sync",
        ]
    )
    run([str(NSSM), "set", SERVICE, "Start", "SERVICE_AUTO_START"])
    run([str(NSSM), "set", SERVICE, "AppStdout", str(DIR / "tunnel_watchdog_service.out.log")])
    run([str(NSSM), "set", SERVICE, "AppStderr", str(DIR / "tunnel_watchdog_service.err.log")])
    run([str(NSSM), "set", SERVICE, "AppRotateFiles", "1"])
    run([str(NSSM), "set", SERVICE, "AppRotateBytes", "1048576"])
    # Restart on failure
    run([str(NSSM), "set", SERVICE, "AppExit", "Default", "Restart"])
    run([str(NSSM), "set", SERVICE, "AppRestartDelay", "5000"])
    # Depend on cloudflared so tunnel metrics exist after boot
    subprocess.run(
        ["sc.exe", "config", SERVICE, "depend=", "cloudflared"],
        check=False,
    )
    print(f"Service {SERVICE} installed")


def start_and_verify() -> None:
    run([str(NSSM), "start", SERVICE])
    # One-shot sync immediately (service also loops)
    print("Running one-shot sync…")
    result = subprocess.run(
        [str(PYTHON), str(WATCHDOG), "--once"],
        cwd=str(DIR),
        text=True,
        capture_output=True,
        check=False,
    )
    print((result.stdout or "") + (result.stderr or ""))
    status = subprocess.run(
        ["sc.exe", "query", SERVICE], capture_output=True, text=True, check=False
    )
    print(status.stdout)


def main() -> None:
    ensure_admin()
    ensure_python()
    ensure_ssh_key()
    install_pubkey_on_vps()
    ensure_nssm()
    stop_conflicts()
    install_service()
    start_and_verify()
    print(
        "\nDone.\n"
        f"  sc query {SERVICE}\n"
        f"  Get-Content '{DIR / 'tunnel_watchdog.log'}' -Tail 30 -Wait\n"
        f"  ssh -i '{KEY}' root@{HOST} "
        "\"grep ^AIFACE_BASE_URL= /opt/salary-box-aiface-sync/.env\"\n"
    )


if __name__ == "__main__":
    main()
