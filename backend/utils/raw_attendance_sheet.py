"""Append face-scanner punches to Raw_Attendance tab (no employee mapping)."""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone

from models.sheets import get_spreadsheet
from utils.scanner_user_cache import name_for_pin

IST = timezone(timedelta(hours=5, minutes=30))

RAW_TAB = "Raw_Attendance"
RAW_HEADERS = [
    "Record_ID",
    "Device_SN",
    "Employee_ID",
    "Employee_Name",
    "Punch_Timestamp",
    "Punch_Date",
    "Punch_Time",
    "Verify_Mode",
    "InOut",
    "Event",
    "Synced_At",
]


def _open_raw_ws():
    import gspread

    ss = get_spreadsheet()
    try:
        ws = ss.worksheet(RAW_TAB)
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(title=RAW_TAB, rows=3000, cols=len(RAW_HEADERS))
        ws.append_row(RAW_HEADERS)
    if not ws.row_values(1):
        ws.append_row(RAW_HEADERS)
    return ws


def _record_id(sn: str, pin: str, ts: str, punch: str, verify: str = "") -> str:
    raw = "|".join([sn, pin, ts, punch, verify])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def append_scanner_rows(rows: list[dict], *, device_sn: str = "AYTD26044332") -> dict:
    """
    rows: [{scanner_user_id, name?, timestamp, punch_type?, verify_mode?}, ...]
    Writes only to Raw_Attendance. First scan of day=in, second=out, etc.
    """
    if not rows:
        return {"inserted": 0, "duplicates": 0}

    ws = _open_raw_ws()
    existing = {str(v).strip() for v in ws.col_values(1)[1:] if v}

    day_counts: dict[str, int] = {}
    try:
        # Only scan recent rows for in/out sequencing (avoid full-sheet read every punch).
        vals = ws.get_all_values()
        for row in vals[-400:]:
            if len(row) < 5:
                continue
            pin = str(row[2] if len(row) > 2 else "").strip()
            day = str(row[5] if len(row) > 5 else row[4][:10] if len(row) > 4 else "").strip()
            if pin and day:
                key = f"{pin}|{day}"
                day_counts[key] = day_counts.get(key, 0) + 1
    except Exception:
        pass

    synced_at = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")
    to_write = []
    duplicates = 0

    for row in rows:
        pin = str(row.get("scanner_user_id") or row.get("pin") or "").strip()
        ts = str(row.get("timestamp") or "").strip().replace("T", " ")[:19]
        if not pin or not ts:
            continue
        name = (row.get("name") or name_for_pin(pin) or "").strip()
        day = ts[:10] if len(ts) >= 10 else ""
        key = f"{pin}|{day}"
        seq = day_counts.get(key, 0)
        # Salon rule: 1st scan of day = in, 2nd = out (ignore device flags)
        punch = "in" if seq % 2 == 0 else "out"
        day_counts[key] = seq + 1

        verify = str(row.get("verify_mode") or "")
        rid = _record_id(device_sn, pin, ts, punch, verify)
        if rid in existing:
            duplicates += 1
            continue

        to_write.append([
            rid,
            device_sn,
            pin,
            name,
            ts,
            day,
            ts[11:19] if len(ts) >= 19 else "",
            verify,
            punch,
            str(row.get("event") or ""),
            synced_at,
        ])
        existing.add(rid)

    if to_write:
        ws.append_rows(to_write, value_input_option="USER_ENTERED")
        try:
            from models.sheets import _invalidate_sheet_cache
            _invalidate_sheet_cache(RAW_TAB)
        except Exception:
            pass

    return {"inserted": len(to_write), "duplicates": duplicates, "received": len(rows)}
