"""Parse AiFace / ZKTeco scanner logs (ATTLOG push and CSV export)."""

import csv
import io
import re
from datetime import datetime, timedelta, timezone
from typing import Optional

from utils.datetime_utils import parse_timestamp

IST = timezone(timedelta(hours=5, minutes=30))

# ZKTeco verify modes — 15 = face
VERIFY_FACE = {15, 255, "15", "255", "face", "Face"}


def normalize_timestamp(raw: str) -> str:
    """Return ISO timestamp with IST offset for sheet storage."""
    raw = (raw or "").strip()
    if not raw:
        return ""
    if "+" in raw or raw.endswith("Z"):
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(IST).isoformat()
        except ValueError:
            pass
    for fmt in (
        "%Y-%m-%d %H:%M:%S",
        "%Y/%m/%d %H:%M:%S",
        "%d-%m-%Y %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
    ):
        try:
            dt = datetime.strptime(raw, fmt).replace(tzinfo=IST)
            return dt.isoformat()
        except ValueError:
            continue
    try:
        return parse_timestamp(raw, {}).isoformat()
    except Exception:
        return raw


def _punch_type_from_inout(inout: str) -> Optional[str]:
    v = (inout or "").strip().lower()
    if v in ("in", "check in", "checkin", "punch in", "0"):
        return "in"
    if v in ("out", "check out", "checkout", "punch out", "1"):
        return "out"
    return None


def _punch_type_from_status(status: str) -> Optional[str]:
    v = str(status or "").strip()
    if v == "0":
        return "in"
    if v == "1":
        return "out"
    return None


def parse_attlog_line(line: str) -> Optional[dict]:
    """
    Parse one ATTLOG line from ZKTeco push.
    Formats:
      PIN\\tDateTime\\tStatus\\tVerify...
      2 2026-07-10 09:01:33 0 15 0 0 10
    """
    line = line.strip()
    if not line or line.startswith("#"):
        return None

    if "\t" in line:
        parts = [p.strip() for p in line.split("\t") if p.strip()]
    else:
        parts = line.split()

    if len(parts) < 3:
        return None

    pin = parts[0]
    # Find datetime — YYYY-MM-DD HH:MM:SS spans two tokens or one
    ts = None
    status = None
    verify = None

    if len(parts) >= 3 and re.match(r"\d{4}[-/]\d{2}[-/]\d{2}", parts[1]):
        ts = f"{parts[1]} {parts[2]}" if len(parts) > 2 and ":" in parts[2] else parts[1]
        status = parts[3] if len(parts) > 3 else "0"
        verify = parts[4] if len(parts) > 4 else None
    elif len(parts) >= 2:
        ts = parts[1]
        status = parts[2] if len(parts) > 2 else "0"
        verify = parts[3] if len(parts) > 3 else None

    punch_type = _punch_type_from_status(status) or "auto"

    return {
        "scanner_user_id": str(pin),
        "timestamp": normalize_timestamp(ts or ""),
        "punch_type": punch_type,
        "verify_mode": verify,
        "raw": line,
    }


def parse_user_line(line: str) -> Optional[dict]:
    """Parse USER line from device sync (tab or key=value)."""
    line = line.strip()
    if not line:
        return None

    pin = None
    name = None

    if "PIN=" in line.upper() or "NAME=" in line.upper():
        for part in re.split(r"\t+", line):
            part = part.strip()
            upper = part.upper()
            if upper.startswith("PIN="):
                pin = part.split("=", 1)[1].strip()
            elif upper.startswith("NAME="):
                name = part.split("=", 1)[1].strip()
    elif "\t" in line:
        parts = [p.strip() for p in line.split("\t")]
        if parts:
            pin = parts[0]
            if len(parts) > 1:
                name = parts[1]
    else:
        parts = line.split()
        if parts:
            pin = parts[0]
            if len(parts) > 1:
                name = " ".join(parts[1:])

    if not pin:
        return None
    return {"scanner_user_id": str(pin), "name": name or ""}


def parse_user_body(body: str) -> list[dict]:
    rows = []
    for line in body.replace("\r\n", "\n").split("\n"):
        if not line.strip():
            continue
        row = parse_user_line(line)
        if row and row.get("scanner_user_id"):
            rows.append(row)
    return rows


def parse_attlog_body(body: str) -> list[dict]:
    rows = []
    for line in body.replace("\r\n", "\n").split("\n"):
        row = parse_attlog_line(line)
        if row and row.get("timestamp"):
            rows.append(row)
    return rows


def parse_device_csv(text: str) -> list[dict]:
    """
    Parse CSV from AiFace management software (Log Info → Save logs as CSV).
    Expected columns: Time, ID, Name, Verify mode, Inout, Event, Note, Photo
    """
    rows = []
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return rows

    fields = {f.strip().lower(): f for f in reader.fieldnames if f}

    def col(*names):
        for n in names:
            if n in fields:
                return fields[n]
        return None

    time_col = col("time", "datetime", "date time")
    id_col = col("id", "pin", "user id", "userid")
    name_col = col("name", "user name", "employee")
    inout_col = col("inout", "in/out", "status", "punch type")
    verify_col = col("verify mode", "verify", "verification")

    for line in reader:
        time_val = (line.get(time_col) or "").strip() if time_col else ""
        pin = (line.get(id_col) or "").strip() if id_col else ""
        name = (line.get(name_col) or "").strip() if name_col else ""
        inout = (line.get(inout_col) or "").strip() if inout_col else ""
        verify = (line.get(verify_col) or "").strip() if verify_col else ""

        if not time_val and not pin:
            continue

        punch_type = _punch_type_from_inout(inout) or "auto"

        rows.append({
            "scanner_user_id": pin,
            "name": name,
            "timestamp": normalize_timestamp(time_val),
            "punch_type": punch_type,
            "verify_mode": verify,
            "raw": dict(line),
        })
    return rows
