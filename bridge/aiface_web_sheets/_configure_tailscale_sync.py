"""Point salarybox-aiface-sync at the laptop Tailscale portproxy URL."""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import paramiko

DIR = Path(__file__).resolve().parent
HOST = "103.204.169.245"
REMOTE_ENV = "/opt/salary-box-aiface-sync/.env"
KEY_FILE = DIR / "vps_tunnel_watchdog_ed25519"
SCANNER_IP = "192.168.1.200"
SCANNER_SN = "AYTD26044332"
POLL_SECONDS = "60"


def load_pass() -> str:
    env = DIR / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().startswith("VPS_PASS="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return __import__("os").environ.get("VPS_PASS", "").strip()


def connect() -> paramiko.SSHClient:
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    if KEY_FILE.is_file():
        client.connect(HOST, username="root", key_filename=str(KEY_FILE), timeout=25)
        return client
    password = load_pass()
    if not password:
        raise SystemExit("Missing VPS SSH key/password")
    client.connect(HOST, username="root", password=password, timeout=25)
    return client


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "laptop_tailscale_ip",
        help="Laptop Tailscale IPv4, e.g. 100.64.1.2",
    )
    parser.add_argument("--port", default="19200")
    args = parser.parse_args()
    base = f"http://{args.laptop_tailscale_ip}:{args.port}"

    client = connect()
    cmd = f"""
set -e
test -f {REMOTE_ENV}
python3 - <<'PY'
from pathlib import Path
path = Path("{REMOTE_ENV}")
updates = {{
    "AIFACE_BASE_URL": "{base}",
    "AIFACE_IP": "{SCANNER_IP}",
    "AIFACE_SN": "{SCANNER_SN}",
    "POLL_INTERVAL_SECONDS": "{POLL_SECONDS}",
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
# Stop Cloudflare-oriented helpers; Tailscale is the permanent path.
systemctl disable --now salarybox-scanner-pull 2>/dev/null || true
systemctl enable salarybox-aiface-sync
systemctl restart salarybox-aiface-sync
sleep 3
systemctl is-active salarybox-aiface-sync
grep -E '^(AIFACE_BASE_URL|AIFACE_IP|AIFACE_SN|POLL_INTERVAL_SECONDS)=' {REMOTE_ENV}
curl -sS -m 15 -o /tmp/aiface_probe.out -w 'probe_http=%{{http_code}}\\n' {base}/logview.html || true
head -c 200 /tmp/aiface_probe.out; echo
journalctl -u salarybox-aiface-sync -n 20 --no-pager
"""
    _, stdout, stderr = client.exec_command(cmd, timeout=90)
    out = (stdout.read() + stderr.read()).decode("utf-8", "replace")
    status = stdout.channel.recv_exit_status()
    client.close()
    print(out.encode("ascii", "replace").decode("ascii"))
    return status


if __name__ == "__main__":
    raise SystemExit(main())
