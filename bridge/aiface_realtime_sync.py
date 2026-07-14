"""
Real-time AiFace → Google Sheet sync (within ~30 seconds).

Connects to the face scanner on your salon LAN (ZKTeco-compatible protocol),
reads new punch events, and sends them to Salary Box API → Google Sheet.

SETUP (one time):
  1. pip install -r bridge/requirements.txt
  2. Set env vars (see below)
  3. Run: python bridge/aiface_realtime_sync.py

ENV:
  SCANNER_API_KEY     — same as VPS env
  SALARYBOX_API       — http://103.204.169.245:8002/api
  DEVICE_IP           — 192.168.5.229
  DEVICE_PORT         — 4370 (default ZKTeco)
  POLL_SECONDS        — 30 (check every 30s = under 1 minute)

Keep this running on a salon PC that stays on the same network as the scanner.
"""

import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))

API_BASE = os.environ.get("SALARYBOX_API", "http://103.204.169.245:8002/api").rstrip("/")
API_KEY = os.environ.get("SCANNER_API_KEY", "")
DEVICE_IP = os.environ.get("DEVICE_IP", "192.168.5.229")
DEVICE_PORT = int(os.environ.get("DEVICE_PORT", "4370"))
POLL_SECONDS = int(os.environ.get("POLL_SECONDS", "30"))
STATE_FILE = Path(os.environ.get("SYNC_STATE", "./bridge/.aiface_sync_state.json"))


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"last_sync": None, "seen": []}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def post_events(events: list[dict]) -> dict:
    body = json.dumps({
        "api_key": API_KEY,
        "branch": "Salon",
        "events": events,
    }).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/attendance/scanner/batch",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def event_key(att) -> str:
    return f"{att.user_id}|{att.timestamp.isoformat()}|{getattr(att, 'punch', getattr(att, 'status', 0))}"


def att_to_row(att) -> dict:
    ts = att.timestamp
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=IST)
    else:
        ts = ts.astimezone(IST)

    # ZKTeco status: 0=check-in, 1=check-out (may vary by device)
    status = getattr(att, "punch", getattr(att, "status", 0))
    punch_type = "out" if status == 1 else "in"

    return {
        "scanner_user_id": str(att.user_id),
        "timestamp": ts.isoformat(),
        "punch_type": punch_type,
    }


def fetch_new_attendance(state: dict) -> list[dict]:
    try:
        from zk import ZK
    except ImportError:
        print("Install pyzk: pip install pyzk")
        sys.exit(1)

    zk = ZK(DEVICE_IP, port=DEVICE_PORT, timeout=10, password=0, force_udp=False, ommit_ping=False)
    conn = zk.connect()
    try:
        records = conn.get_attendance()
    finally:
        conn.disconnect()

    last_sync = state.get("last_sync")
    if last_sync:
        try:
            cutoff = datetime.fromisoformat(last_sync)
            if cutoff.tzinfo is None:
                cutoff = cutoff.replace(tzinfo=IST)
        except ValueError:
            cutoff = datetime.now(IST) - timedelta(hours=24)
    else:
        cutoff = datetime.now(IST) - timedelta(hours=2)

    seen = set(state.get("seen", []))
    new_rows = []
    max_ts = cutoff

    for att in records:
        ts = att.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=IST)
        else:
            ts = ts.astimezone(IST)

        if ts <= cutoff:
            continue

        key = event_key(att)
        if key in seen:
            continue

        new_rows.append(att_to_row(att))
        seen.add(key)
        if ts > max_ts:
            max_ts = ts

    # Keep seen set bounded
    if len(seen) > 5000:
        seen = set(list(seen)[-2000:])

    state["seen"] = list(seen)
    state["last_sync"] = max_ts.isoformat() if new_rows else state.get("last_sync") or cutoff.isoformat()
    return new_rows


def sync_once(state: dict) -> int:
    rows = fetch_new_attendance(state)
    if not rows:
        return 0
    result = post_events(rows)
    save_state(state)
    print(f"{datetime.now(IST).strftime('%H:%M:%S')} → synced {result.get('count', 0)} punch(es), skipped {len(result.get('skipped', []))}")
    return result.get("count", 0)


def main():
    if not API_KEY:
        print("Set SCANNER_API_KEY environment variable")
        sys.exit(1)

    state = load_state()
    print(f"Real-time sync: device {DEVICE_IP}:{DEVICE_PORT} → Google Sheet every {POLL_SECONDS}s")
    print("Press Ctrl+C to stop")

    while True:
        try:
            sync_once(state)
        except Exception as exc:
            print(f"Sync error: {exc}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
