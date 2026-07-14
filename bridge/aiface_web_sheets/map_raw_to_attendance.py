"""
Map Raw_Attendance (device dumps) → attendance tab (Salary Box frontend).

Matches scanner Employee_Name / Employee_ID to Salon employees, then writes
in/out punches the app already reads.

Usage:
  python map_raw_to_attendance.py
  python map_raw_to_attendance.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

load_dotenv()

from aiface_web_to_sheets import Settings, _open_raw_sheet  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
SKIP_NAMES = {"", "2", "22", "1", "4", "100", "test", "demo"}


def norm(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def open_ss(settings: Settings):
    import gspread
    from google.oauth2.service_account import Credentials

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_file(
        str(settings.service_account_json), scopes=scopes
    )
    gc = gspread.authorize(creds)
    return gc.open_by_key(settings.spreadsheet_id)


def load_employees(ss) -> list[dict]:
    """All active employees — scanner names may be Salon or Back Office."""
    rows = ss.worksheet("employees").get_all_records()
    out = []
    for r in rows:
        try:
            int(r.get("id"))
        except (TypeError, ValueError):
            continue
        name = str(r.get("name") or "").strip()
        if not name:
            continue
        out.append(r)
    return out


def load_settings_map(ss) -> dict[str, int]:
    rows = ss.worksheet("settings").get_all_values()
    raw = "{}"
    for r in rows:
        if r and str(r[0]).strip() == "salon_scanner_id_map":
            raw = str(r[1] if len(r) > 1 else "{}")
            break
    try:
        data = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return {}
    out: dict[str, int] = {}
    for pin, emp_id in (data or {}).items():
        try:
            out[str(pin).strip()] = int(emp_id)
        except (TypeError, ValueError):
            continue
    return out


def save_settings_map(ss, mapping: dict[str, int]) -> None:
    ws = ss.worksheet("settings")
    rows = ws.get_all_values()
    payload = json.dumps(mapping)
    for i, row in enumerate(rows[1:], start=2):
        if row and str(row[0]).strip() == "salon_scanner_id_map":
            ws.update_cell(i, 2, payload)
            return
    ws.append_row(["salon_scanner_id_map", payload])


def match_employee(
    pin: str,
    name: str,
    employees: list[dict],
    pin_map: dict[str, int],
) -> dict | None:
    target = norm(name)

    # 1) Explicit PIN map wins when name is junk/empty
    if pin in pin_map and (not target or target in SKIP_NAMES or target.isdigit()):
        emp_id = pin_map[pin]
        for e in employees:
            if int(e["id"]) == emp_id:
                return e

    # 2) Exact name
    if target and target not in SKIP_NAMES and not target.isdigit():
        for e in employees:
            if norm(str(e.get("name", ""))) == target:
                return e
        # First-token / contains (Saburi → Saburi Rane)
        for e in employees:
            ename = norm(str(e.get("name", "")))
            if not ename:
                continue
            if target == ename.split(" ")[0] or ename.startswith(target + " "):
                return e
            if len(target) >= 4 and (target in ename or ename in target):
                return e

    # 3) PIN map with a real name still allowed as fallback
    if pin in pin_map:
        emp_id = pin_map[pin]
        for e in employees:
            if int(e["id"]) == emp_id:
                return e
    return None


def to_iso(ts: str) -> str:
    ts = (ts or "").strip()
    if not ts:
        return ""
    if "T" in ts and ("+" in ts or ts.endswith("Z")):
        return ts
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(ts, fmt).replace(tzinfo=IST).isoformat()
        except ValueError:
            continue
    return ts


def office_coords(ss) -> tuple[float, float]:
    rows = ss.worksheet("branches").get_all_records()
    for r in rows:
        if str(r.get("name", "")).lower() == "salon":
            try:
                return float(r.get("office_lat") or 19.06996), float(
                    r.get("office_lng") or 72.83748
                )
            except (TypeError, ValueError):
                break
    return 19.06996, 72.83748


def next_attendance_id(ws) -> int:
    ids = ws.col_values(1)[1:]
    nums = []
    for v in ids:
        try:
            nums.append(int(v))
        except ValueError:
            continue
    return (max(nums) + 1) if nums else 1


class MapState:
    def __init__(self, path: Path) -> None:
        self.db = sqlite3.connect(str(path))
        self.db.execute(
            """
            CREATE TABLE IF NOT EXISTS mapped_records (
                record_id TEXT PRIMARY KEY,
                mapped_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        self.db.commit()

    def is_mapped(self, record_id: str) -> bool:
        return (
            self.db.execute(
                "SELECT 1 FROM mapped_records WHERE record_id = ? LIMIT 1",
                (record_id,),
            ).fetchone()
            is not None
        )

    def mark_mapped(self, record_ids: list[str]) -> None:
        self.db.executemany(
            "INSERT OR IGNORE INTO mapped_records(record_id) VALUES (?)",
            ((rid,) for rid in record_ids),
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()


def existing_day_punches(att_rows: list[dict], emp_id: int, day: str) -> list[dict]:
    out = []
    for r in att_rows:
        if str(r.get("emp_id")) != str(emp_id):
            continue
        ts = str(r.get("timestamp") or "")
        if ts.startswith(day) or (len(ts) >= 10 and ts[:10] == day):
            out.append(r)
    out.sort(key=lambda r: str(r.get("timestamp") or ""))
    return out


def auto_punch_type(day_rows: list[dict]) -> str:
    """
    Salon rule: 1st scan of the day = punch in, 2nd = punch out,
    3rd = in, 4th = out, and so on. Device InOut flag is ignored.
    """
    count = sum(
        1
        for r in day_rows
        if str(r.get("punch_type") or "").lower() in ("in", "out")
    )
    return "in" if count % 2 == 0 else "out"


def sync(dry_run: bool = False) -> dict[str, Any]:
    settings = Settings.from_env()
    ss = open_ss(settings)
    raw_ws = _open_raw_sheet(settings)
    raw_rows = raw_ws.get_all_records()
    employees = load_employees(ss)
    pin_map = load_settings_map(ss)
    lat, lng = office_coords(ss)

    state = MapState(Path("aiface_mapped_state.db").resolve())
    mapped_new = 0
    written = 0
    unmatched = []
    pin_map_dirty = False

    # Oldest first for correct in/out sequencing
    ordered = sorted(
        list(raw_rows),
        key=lambda r: str(r.get("Punch_Timestamp") or r.get("Synced_At") or ""),
    )

    # Monthly worksheets cache: tab -> (ws, next_id, live_rows, pending)
    month_bufs: dict[str, dict[str, Any]] = {}

    def buf_for(day: str) -> dict[str, Any]:
        year, month = int(day[:4]), int(day[5:7])
        tab = f"attendance_{year:04d}-{month:02d}"
        if tab in month_bufs:
            return month_bufs[tab]
        try:
            ws = ss.worksheet(tab)
        except Exception:
            ws = ss.add_worksheet(title=tab, rows=2000, cols=10)
            ws.append_row(
                [
                    "id",
                    "emp_id",
                    "emp_name",
                    "punch_type",
                    "timestamp",
                    "lat",
                    "lng",
                    "status",
                    "distance_from_office",
                ]
            )
        live = list(ws.get_all_records())
        # Also merge legacy attendance for this month
        try:
            legacy = ss.worksheet("attendance").get_all_records()
            for r in legacy:
                ts = str(r.get("timestamp") or "")
                if ts.startswith(f"{year:04d}-{month:02d}"):
                    live.append(r)
        except Exception:
            pass
        month_bufs[tab] = {
            "ws": ws,
            "next_id": next_attendance_id(ws),
            "live": live,
            "pending": [],
        }
        return month_bufs[tab]

    try:
        newly_mapped: list[str] = []

        for raw in ordered:
            rid = str(raw.get("Record_ID") or "").strip()
            if not rid or state.is_mapped(rid):
                continue

            pin = str(raw.get("Employee_ID") or "").strip()
            name = str(raw.get("Employee_Name") or "").strip()
            ts_raw = str(raw.get("Punch_Timestamp") or "").strip()
            iso = to_iso(ts_raw)
            if not iso:
                continue

            emp = match_employee(pin, name, employees, pin_map)
            if not emp:
                unmatched.append({"record_id": rid, "pin": pin, "name": name, "time": ts_raw})
                continue

            emp_id = int(emp["id"])
            if pin and pin not in pin_map:
                pin_map[pin] = emp_id
                pin_map_dirty = True

            day = iso[:10]
            buf = buf_for(day)
            live_att = buf["live"]
            day_rows = existing_day_punches(live_att, emp_id, day)

            if any(str(r.get("timestamp", "")).startswith(iso[:19]) for r in day_rows):
                newly_mapped.append(rid)
                mapped_new += 1
                continue

            raw_inout = str(raw.get("InOut") or "").strip().lower()
            if raw_inout in ("in", "out"):
                punch_type = raw_inout
            else:
                punch_type = auto_punch_type(day_rows)

            next_id = buf["next_id"]
            row = [
                next_id,
                emp_id,
                emp["name"],
                punch_type,
                iso,
                round(lat, 6),
                round(lng, 6),
                "scanner",
                0,
            ]
            buf["pending"].append(row)
            live_att.append(
                {
                    "id": next_id,
                    "emp_id": emp_id,
                    "emp_name": emp["name"],
                    "punch_type": punch_type,
                    "timestamp": iso,
                    "status": "scanner",
                }
            )
            buf["next_id"] = next_id + 1
            newly_mapped.append(rid)
            mapped_new += 1
            written += 1

        if dry_run:
            print(f"DRY RUN: would write {written}, map {mapped_new}, unmatched {len(unmatched)}")
            for u in unmatched[:15]:
                print(f"  unmatched pin={u['pin']} name={u['name']!r}")
            return {"written": 0, "mapped": mapped_new, "unmatched": unmatched}

        for tab, buf in month_bufs.items():
            if buf["pending"]:
                buf["ws"].append_rows(buf["pending"], value_input_option="RAW")
                print(f"  wrote {len(buf['pending'])} rows -> {tab}")

        if newly_mapped:
            state.mark_mapped(newly_mapped)

        if pin_map_dirty:
            save_settings_map(ss, pin_map)

        print(
            f"Mapped {mapped_new} raw rows -> wrote {written} attendance punches. "
            f"Unmatched: {len(unmatched)}. PIN map size: {len(pin_map)}"
        )
        if unmatched:
            print("Unmatched (fix scanner names to match Salon employees):")
            for u in unmatched[:20]:
                print(f"  ID {u['pin']}: {u['name']!r} @ {u['time']}")

        return {
            "written": written,
            "mapped": mapped_new,
            "unmatched": unmatched,
            "pin_map_size": len(pin_map),
        }
    finally:
        state.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        sync(dry_run=args.dry_run)
        return 0
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
