"""Map Raw_Attendance → monthly attendance_YYYY-MM tabs."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from models.sheets import (
    AttendanceSheet,
    BranchSheet,
    EmployeeSheet,
    SettingsSheet,
    attendance_month_tab,
    get_spreadsheet,
)
from utils.datetime_utils import now_iso

IST = timezone(timedelta(hours=5, minutes=30))
SKIP_NAMES = {"", "2", "22", "1", "4", "100", "test", "demo"}
STATE_DB = Path(__file__).resolve().parent.parent / "data" / "raw_mapped.db"
RAW_TAB = "Raw_Attendance"


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _to_iso(ts: str) -> str:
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


def _load_pin_map() -> dict[str, int]:
    raw = SettingsSheet.get("salon_scanner_id_map", "{}")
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


def _save_pin_map(mapping: dict[str, int]) -> None:
    SettingsSheet.set("salon_scanner_id_map", json.dumps(mapping))


def _match_employee(pin: str, name: str, employees: list[dict], pin_map: dict[str, int]) -> Optional[dict]:
    target = _norm(name)

    if pin in pin_map and (not target or target in SKIP_NAMES or target.isdigit()):
        emp_id = pin_map[pin]
        for e in employees:
            if int(e["id"]) == emp_id:
                return e

    if target and target not in SKIP_NAMES and not target.isdigit():
        for e in employees:
            if _norm(str(e.get("name", ""))) == target:
                return e
        for e in employees:
            ename = _norm(str(e.get("name", "")))
            if not ename:
                continue
            if target == ename.split(" ")[0] or ename.startswith(target + " "):
                return e
            if len(target) >= 4 and (target in ename or ename in target):
                return e

    if pin in pin_map:
        emp_id = pin_map[pin]
        for e in employees:
            if int(e["id"]) == emp_id:
                return e
    return None


def _office_coords() -> tuple[float, float]:
    for b in BranchSheet.all():
        if str(b.get("name", "")).lower() == "salon":
            try:
                return float(b.get("office_lat") or 19.06996), float(b.get("office_lng") or 72.83748)
            except (TypeError, ValueError):
                break
    s = SettingsSheet.get_all()
    try:
        return float(s.get("office_lat") or 19.06996), float(s.get("office_lng") or 72.83748)
    except (TypeError, ValueError):
        return 19.06996, 72.83748


class _MapState:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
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
        if not record_ids:
            return
        self.db.executemany(
            "INSERT OR IGNORE INTO mapped_records(record_id) VALUES (?)",
            ((rid,) for rid in record_ids),
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()


def _open_raw_rows(*, fresh: bool = False) -> list[dict]:
    """Read Raw_Attendance. Use fresh=True after iclock ingest so new rows are visible."""
    from models.sheets import _get_cached_records, _invalidate_sheet_cache, get_spreadsheet

    if fresh:
        _invalidate_sheet_cache(RAW_TAB)
    try:
        return [dict(r) for r in _get_cached_records(RAW_TAB)]
    except Exception:
        import gspread

        ss = get_spreadsheet()
        try:
            ws = ss.worksheet(RAW_TAB)
        except gspread.WorksheetNotFound:
            return []
        return [dict(r) for r in ws.get_all_records()]


def map_pending_raw_to_attendance(*, limit: int = 500, fresh_raw: bool = False) -> dict[str, Any]:
    """
    Map unmatched Raw_Attendance rows into monthly attendance_YYYY-MM tabs.
    Dedupes same-second punches. Display uses first-in / last-out.
    """
    import time as _time

    employees = EmployeeSheet.all()
    pin_map = _load_pin_map()
    pin_map_dirty = False
    lat, lng = _office_coords()
    state = _MapState(STATE_DB)

    written = 0
    skipped = 0
    unmatched = 0
    newly_mapped: list[str] = []
    quota_error = None

    # Cache month rows in memory while mapping
    month_cache: dict[str, list[dict]] = {}

    try:
        try:
            raw_rows = _open_raw_rows(fresh=fresh_raw)
        except Exception as exc:
            msg = str(exc)
            if "429" in msg or "Quota" in msg:
                return {
                    "written": 0,
                    "skipped": 0,
                    "unmatched": 0,
                    "mapped_marked": 0,
                    "pin_map_size": len(pin_map),
                    "quota_blocked": True,
                    "error": msg[:200],
                    "at": now_iso({}),
                }
            raise

        # Oldest first for correct in/out sequencing
        ordered = sorted(
            raw_rows,
            key=lambda r: str(r.get("Punch_Timestamp") or r.get("Synced_At") or ""),
        )
        if limit and len(ordered) > limit:
            # Prefer recent unmapped — still process chronologically within window
            ordered = ordered[-limit:]

        pending = []
        for raw in ordered:
            rid = str(raw.get("Record_ID") or "").strip()
            if not rid or state.is_mapped(rid):
                continue
            pending.append(raw)

        # Nothing new — avoid month sheet reads
        if not pending:
            return {
                "written": 0,
                "skipped": 0,
                "unmatched": 0,
                "mapped_marked": 0,
                "pin_map_size": len(pin_map),
                "pending": 0,
                "at": now_iso({}),
            }

        for raw in pending:
            rid = str(raw.get("Record_ID") or "").strip()
            pin = str(raw.get("Employee_ID") or "").strip()
            name = str(raw.get("Employee_Name") or "").strip()
            iso = _to_iso(str(raw.get("Punch_Timestamp") or "").strip())
            if not iso:
                skipped += 1
                continue

            emp = _match_employee(pin, name, employees, pin_map)
            if not emp:
                unmatched += 1
                continue

            emp_id = int(emp["id"])
            if pin and pin not in pin_map:
                pin_map[pin] = emp_id
                pin_map_dirty = True

            day = iso[:10]
            try:
                year, month = int(day[:4]), int(day[5:7])
            except Exception:
                skipped += 1
                continue

            tab = attendance_month_tab(year, month)
            if tab not in month_cache:
                try:
                    month_cache[tab] = list(AttendanceSheet.for_month(year, month))
                except Exception as exc:
                    msg = str(exc)
                    if "429" in msg or "Quota" in msg:
                        quota_error = msg[:200]
                        break
                    raise
            live = month_cache[tab]

            # Same-second duplicate → mark mapped, do not write again
            if any(
                str(r.get("emp_id")) == str(emp_id)
                and str(r.get("timestamp", "")).startswith(iso[:19])
                for r in live
            ):
                newly_mapped.append(rid)
                continue

            # Alternate in/out from existing day punches for this employee
            day_rows = [
                r
                for r in live
                if str(r.get("emp_id")) == str(emp_id)
                and str(r.get("timestamp", ""))[:10] == day
            ]
            day_rows.sort(key=lambda r: str(r.get("timestamp") or ""))
            count = sum(
                1
                for r in day_rows
                if str(r.get("punch_type") or "").lower() in ("in", "out")
            )
            punch_type = "in" if count % 2 == 0 else "out"

            # Prefer cleaned Raw InOut when present
            raw_inout = str(raw.get("InOut") or "").strip().lower()
            if raw_inout in ("in", "out"):
                punch_type = raw_inout

            try:
                rec = AttendanceSheet.add(
                    emp_id=emp_id,
                    emp_name=str(emp.get("name") or name or pin),
                    punch_type=punch_type,
                    timestamp=iso,
                    lat=lat,
                    lng=lng,
                    status="scanner",
                    distance=0,
                )
            except Exception as exc:
                msg = str(exc)
                if "429" in msg or "Quota" in msg:
                    quota_error = msg[:200]
                    break
                raise
            live.append(rec)
            newly_mapped.append(rid)
            written += 1
            # Small pause every few writes to ease Sheets write quota
            if written % 10 == 0:
                _time.sleep(1.2)

        state.mark_mapped(newly_mapped)
        if pin_map_dirty:
            try:
                _save_pin_map(pin_map)
            except Exception:
                pass

        # Invalidate only tabs we touched (full clear blows Sheets read quota).
        try:
            from models.sheets import _invalidate_sheet_cache

            for tab in month_cache:
                _invalidate_sheet_cache(tab)
            _invalidate_sheet_cache(RAW_TAB)
        except Exception:
            pass

        result = {
            "written": written,
            "skipped": skipped,
            "unmatched": unmatched,
            "mapped_marked": len(newly_mapped),
            "pin_map_size": len(pin_map),
            "pending_seen": len(pending),
            "at": now_iso({}),
        }
        if quota_error:
            result["quota_blocked"] = True
            result["error"] = quota_error
        return result
    finally:
        state.close()
