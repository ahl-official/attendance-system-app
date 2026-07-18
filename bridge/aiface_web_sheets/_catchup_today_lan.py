"""One-shot: pull today's punches from SA-A120 via getlog and write Raw_Attendance."""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

# Allow importing Google push helpers from the live connector.
sys.path.insert(0, str(ROOT))
from aiface_web_to_sheets import (  # noqa: E402
    AiFaceClient,
    Settings,
    normalize,
    push_to_google,
    trigger_vps_map_raw,
)

IST = timezone(timedelta(hours=5, minutes=30))
TODAY = datetime.now(IST).strftime("%Y-%m-%d")


def main() -> int:
    settings = Settings.from_env()
    # Force current scanner IP from .env (192.168.1.200)
    client = AiFaceClient(settings)
    print(f"device={settings.device_api_url} sn={settings.expected_serial} today={TODAY}")

    collected: list[dict] = []
    index = 0
    pages = 0
    max_pages = 40
    serial = settings.expected_serial
    total_count = 0

    while pages < max_pages:
        page = client.get_logs(index)
        pages += 1
        serial = str(page.get("sn") or serial).strip()
        total_count = int(page.get("count") or total_count)
        records = list(page.get("record") or [])
        if not records:
            break

        stop = False
        for rec in records:
            ts = str(rec.get("time") or "")
            if ts.startswith(TODAY):
                collected.append(rec)
            else:
                # getlog returns newest first; older than today means we are done
                stop = True
                break
        if stop:
            break
        next_index = int(page.get("to", index + len(records)))
        if next_index <= index:
            break
        index = next_index
        time.sleep(0.15)

    print(f"today_records={len(collected)} device_count={total_count} pages={pages}")
    if not collected:
        print("nothing_to_push")
        return 0

    # Newest first from device → assign stable sequences from total_count downward,
    # then write oldest-first for chronological Raw_Attendance.
    normalized_newest_first = [
        normalize(serial=serial, source_sequence=total_count - offset, record=record)
        for offset, record in enumerate(collected)
    ]
    normalized = list(reversed(normalized_newest_first))
    push_to_google(settings, normalized)
    print(json.dumps({"pushed": len(normalized), "newest": normalized[-1]}, ensure_ascii=True))
    try:
        trigger_vps_map_raw()
        print("vps_map_triggered")
    except Exception as exc:
        print(f"vps_map_failed: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
