"""Keep VPS salarybox-aiface-sync pointed at the live Quick Tunnel URL.

Polls cloudflared metrics (127.0.0.1:20241) every POLL_INTERVAL seconds.
When the trycloudflare.com hostname changes (or first seen), updates
/opt/salary-box-aiface-sync/.env over SSH and restarts the sync unit.

Designed to run as a long-lived Windows Service (or a forever loop).
"""
from __future__ import annotations

import os
import re
import signal
import sys
import time
from pathlib import Path

import paramiko
import requests

DIR = Path(__file__).resolve().parent
URL_FILE = DIR / ".tunnel_url_state"
LOG_FILE = DIR / "tunnel_watchdog.log"
KEY_FILE = Path(
    os.environ.get("VPS_SSH_KEY", str(DIR / "vps_tunnel_watchdog_ed25519"))
)
PASS = os.environ.get("VPS_PASS", "")
HOST = os.environ.get("VPS_HOST", "103.204.169.245")
REMOTE_ENV = "/opt/salary-box-aiface-sync/.env"
METRICS_URL = os.environ.get(
    "CLOUDFLARED_METRICS_URL", "http://127.0.0.1:20241/metrics"
)
POLL_INTERVAL = int(os.environ.get("WATCHDOG_POLL_SECONDS", "30"))
SCANNER_IP = "192.168.1.200"
SCANNER_SN = "AYTD26044332"
SYNC_POLL = "60"

HOSTNAME_RE = re.compile(
    r'userHostname="(https://[a-z0-9-]+\.trycloudflare\.com)"', re.I
)
URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.I)

_stop = False


def _log(msg: str) -> None:
    line = time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg
    print(line, flush=True)
    try:
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def _handle_signal(signum, frame) -> None:  # noqa: ARG001
    global _stop
    _stop = True
    _log(f"stop signal {signum}")


def read_url_from_metrics() -> str | None:
    try:
        response = requests.get(METRICS_URL, timeout=5)
        response.raise_for_status()
    except requests.RequestException as exc:
        _log(f"metrics unreachable: {exc}")
        return None
    match = HOSTNAME_RE.search(response.text)
    if match:
        return match.group(1).rstrip("/")
    # Fallback: any trycloudflare URL embedded in metrics text
    found = URL_RE.findall(response.text)
    return found[-1].rstrip("/") if found else None


def tunnel_is_ready(url: str) -> tuple[bool, str]:
    try:
        response = requests.get(
            f"{url.rstrip('/')}/logview.html",
            timeout=12,
            allow_redirects=False,
        )
        code = response.status_code
        if code >= 500:
            return False, f"http {code}"
        if 200 <= code < 500:
            return True, f"http {code}"
        return False, f"http {code}"
    except requests.RequestException as exc:
        return False, str(exc)


def _connect() -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    if KEY_FILE.is_file():
        client.connect(
            HOST,
            username="root",
            key_filename=str(KEY_FILE),
            timeout=20,
            allow_agent=False,
            look_for_keys=False,
        )
    elif PASS:
        client.connect(HOST, username="root", password=PASS, timeout=20)
    else:
        raise RuntimeError(
            f"Missing SSH credential. Create {KEY_FILE} or set VPS_PASS."
        )
    return client


def update_vps(url: str) -> None:
    c = _connect()
    cmd = f"""
set -e
test -f {REMOTE_ENV}
python3 - <<'PY'
from pathlib import Path

path = Path("{REMOTE_ENV}")
updates = {{
    "AIFACE_BASE_URL": "{url}",
    "AIFACE_IP": "{SCANNER_IP}",
    "AIFACE_SN": "{SCANNER_SN}",
    "POLL_INTERVAL_SECONDS": "{SYNC_POLL}",
}}
lines = path.read_text(encoding="utf-8").splitlines()
seen = set()
out = []
for line in lines:
    key = line.split("=", 1)[0].strip() if "=" in line else ""
    if key in updates:
        out.append(f"{{key}}={{updates[key]}}")
        seen.add(key)
    else:
        out.append(line)
for key, value in updates.items():
    if key not in seen:
        out.append(f"{{key}}={{value}}")
path.write_text("\\n".join(out) + "\\n", encoding="utf-8")
PY
chmod 600 {REMOTE_ENV}
systemctl enable salarybox-aiface-sync
systemctl restart salarybox-aiface-sync
sleep 4
systemctl is-active salarybox-aiface-sync
grep -E '^(AIFACE_BASE_URL|AIFACE_IP|AIFACE_SN|POLL_INTERVAL_SECONDS)=' {REMOTE_ENV}
"""
    _, o, e = c.exec_command(cmd, timeout=60)
    out = (o.read() + e.read()).decode("utf-8", "replace")
    status = o.channel.recv_exit_status()
    c.close()
    _log(out.encode("ascii", "replace").decode("ascii").strip())
    if status != 0:
        raise RuntimeError(f"VPS update failed with exit code {status}")


def load_prev() -> str:
    if URL_FILE.exists():
        return URL_FILE.read_text(encoding="utf-8").strip()
    return ""


def save_prev(url: str) -> None:
    URL_FILE.write_text(url + "\n", encoding="utf-8")


def sync_once() -> None:
    url = read_url_from_metrics()
    if not url:
        _log("no trycloudflare hostname in metrics yet")
        return

    prev = load_prev()
    healthy, detail = tunnel_is_ready(url)
    if not healthy:
        _log(f"tunnel not ready ({detail}): {url}")
        return

    if url == prev:
        _log(f"ok unchanged {url}")
        return

    _log(f"URL change detected: {prev or '(none)'} -> {url}")
    update_vps(url)
    save_prev(url)
    _log(f"VPS updated to {url}")


def run_forever() -> int:
    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    _log(
        f"watchdog start poll={POLL_INTERVAL}s metrics={METRICS_URL} "
        f"key={KEY_FILE.name if KEY_FILE.is_file() else 'NONE'}"
    )
    while not _stop:
        try:
            sync_once()
        except Exception as exc:  # noqa: BLE001 — keep service alive
            _log(f"error: {exc}")
        for _ in range(POLL_INTERVAL):
            if _stop:
                break
            time.sleep(1)
    _log("watchdog stopped")
    return 0


def main() -> int:
    # One-shot mode for manual/cron: python _tunnel_url_watchdog.py --once
    if "--once" in sys.argv:
        sync_once()
        return 0
    return run_forever()


if __name__ == "__main__":
    raise SystemExit(main())
