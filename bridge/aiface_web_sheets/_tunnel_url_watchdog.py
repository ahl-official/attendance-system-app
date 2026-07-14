"""Keep VPS AIFACE_BASE_URL in sync with the current trycloudflare quick-tunnel URL."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

import paramiko

DIR = Path(__file__).resolve().parent
ERR_LOG = DIR / "tunnel_err.txt"
URL_FILE = DIR / "tunnel_url.txt"
PASS = os.environ.get("VPS_PASS", "")
HOST = "103.204.169.245"
REMOTE_ENV = "/opt/salary-box-aiface-sync/.env"
PAT = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")


def current_url() -> str | None:
    if not ERR_LOG.exists():
        return None
    text = ERR_LOG.read_text(encoding="utf-8", errors="replace")
    matches = PAT.findall(text)
    return matches[-1] if matches else None


def update_vps(url: str) -> None:
    if not PASS:
        raise RuntimeError("VPS_PASS env not set")
    c = paramiko.SSHClient()
    c.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    c.connect(HOST, username="root", password=PASS, timeout=20)
    cmd = f"""
set -e
test -f {REMOTE_ENV}
sed -i 's|^AIFACE_BASE_URL=.*|AIFACE_BASE_URL={url}|' {REMOTE_ENV}
systemctl restart salarybox-aiface-sync
sleep 2
systemctl is-active salarybox-aiface-sync
grep AIFACE_BASE_URL {REMOTE_ENV}
"""
    _, o, e = c.exec_command(cmd, timeout=60)
    out = (o.read() + e.read()).decode("utf-8", "replace")
    c.close()
    print(out.encode("ascii", "replace").decode("ascii"))


def main() -> None:
    url = current_url()
    if not url:
        print("no tunnel url yet")
        return
    prev = URL_FILE.read_text(encoding="utf-8").strip() if URL_FILE.exists() else ""
    if url == prev:
        print("unchanged", url)
        return
    print("updating VPS to", url)
    update_vps(url)
    URL_FILE.write_text(url + "\n", encoding="utf-8")
    print("updated")


if __name__ == "__main__":
    main()
