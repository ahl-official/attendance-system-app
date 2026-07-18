"""Catch up: push recent device punches missing from Raw, then trigger VPS map.
Also print pin-map coverage for short enroll IDs.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
load_dotenv(ROOT / ".env")

from aiface_web_to_sheets import (  # noqa: E402
    AiFaceClient,
    Settings,
    State,
    normalize,
    push_to_google,
    trigger_vps_map_raw,
)


def collect_pages(client: AiFaceClient, want: int) -> list[dict]:
    head = client.get_logs(0)
    collected = list(head.get("record") or [])
    next_index = int(head.get("to", len(collected)))
    pages = 1
    while len(collected) < want and pages < 30:
        page = client.get_logs(next_index)
        records = list(page.get("record") or [])
        if not records:
            break
        collected.extend(records)
        new_next = int(page.get("to", next_index + len(records)))
        if new_next <= next_index:
            break
        next_index = new_next
        pages += 1
    return collected[:want], head


def main() -> int:
    settings = Settings.from_env()
    state = State(settings.state_db)
    client = AiFaceClient(settings)

    want = int(os.getenv("CATCHUP_COUNT", "150"))
    collected, head = collect_pages(client, want)
    current_count = int(head.get("count") or 0)
    serial = str(head.get("sn") or settings.expected_serial).strip()

    print(f"device_count={current_count} fetched={len(collected)} last_total={state.get_int('last_total_count')}")

    normalized = []
    for offset, record in enumerate(collected):
        # newest first at offset 0 → sequence = current_count - offset
        normalized.append(
            normalize(
                serial=serial,
                source_sequence=current_count - offset,
                record=record,
            )
        )

    unsent = [r for r in normalized if not state.is_sent(r["record_id"])]
    print(f"unsent_among_fetched={len(unsent)}")
    for r in unsent[:20]:
        print(f"  MISSING {r['employee_id']} {r['employee_name']!r} {r['punch_timestamp']}")

    if unsent:
        # oldest first
        batch = list(reversed(unsent))
        push_to_google(settings, batch)
        state.mark_sent(r["record_id"] for r in batch)
        print(f"pushed={len(batch)}")
        try:
            trigger_vps_map_raw()
        except Exception as exc:
            print("map_trigger_error", exc)
    else:
        print("nothing_missing_in_recent_window")
        try:
            trigger_vps_map_raw()
        except Exception as exc:
            print("map_trigger_error", exc)

    # keep cursor in sync
    state.set_int("last_total_count", current_count)
    state.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
