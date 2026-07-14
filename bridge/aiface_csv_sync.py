"""
Sync AiFace CSV exports → Salary Box API → Google Sheet.

1. In AiFace software: Report → Log Info → Save logs as CSV
2. Save to the watch folder (default: ./scanner_exports)
3. This script uploads new CSV files automatically

Usage:
  set SCANNER_API_KEY=your-secret
  set SALARYBOX_API=http://103.204.169.245:8002/api
  python aiface_csv_sync.py
  python aiface_csv_sync.py --once path\\to\\logs.csv
"""

import argparse
import json
import os
import time
import urllib.request
from pathlib import Path

API_BASE = os.environ.get("SALARYBOX_API", "http://103.204.169.245:8002/api").rstrip("/")
API_KEY = os.environ.get("SCANNER_API_KEY", "")
WATCH_DIR = Path(os.environ.get("SCANNER_CSV_DIR", "./scanner_exports"))
STATE_FILE = Path(os.environ.get("SCANNER_SYNC_STATE", "./scanner_exports/.synced.json"))
POLL_SECONDS = int(os.environ.get("SCANNER_POLL_SECONDS", "30"))


def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"files": {}}


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2), encoding="utf-8")


def upload_csv(path: Path) -> dict:
    if not API_KEY:
        raise SystemExit("Set SCANNER_API_KEY")
    text = path.read_text(encoding="utf-8-sig")
    body = json.dumps({"api_key": API_KEY, "branch": "Salon", "csv_text": text}).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/attendance/scanner/csv",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def process_file(path: Path, state: dict) -> None:
    key = str(path.resolve())
    mtime = path.stat().st_mtime
    if state["files"].get(key) == mtime:
        return
    print(f"Uploading {path.name}...")
    result = upload_csv(path)
    print(f"  → created {result.get('count', 0)}, skipped {len(result.get('skipped', []))}, dup {result.get('duplicates', 0)}")
    state["files"][key] = mtime
    save_state(state)


def watch_loop() -> None:
    WATCH_DIR.mkdir(parents=True, exist_ok=True)
    state = load_state()
    print(f"Watching {WATCH_DIR.resolve()} every {POLL_SECONDS}s")
    while True:
        for path in sorted(WATCH_DIR.glob("*.csv")):
            try:
                process_file(path, state)
            except Exception as exc:
                print(f"  ERROR {path.name}: {exc}")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Sync AiFace CSV logs to Salary Box")
    parser.add_argument("--once", help="Upload a single CSV file and exit")
    args = parser.parse_args()

    if args.once:
        result = upload_csv(Path(args.once))
        print(json.dumps(result, indent=2))
    else:
        watch_loop()
