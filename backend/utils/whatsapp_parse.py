"""WhatsApp absence-approval message parser.

Expected pattern (labels case-insensitive, flexible spacing):

16/07/2026
Name: gauri
Department: Ahl
Type:  half day
Reason:Body pain
Approved By: Daisy maam
Handover Done With: none
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

_DATE_RE = re.compile(
    r"^\s*(\d{1,2})[/-](\d{1,2})[/-](\d{2,4})\s*$",
    re.MULTILINE,
)
_FIELD_RE = re.compile(
    r"^\s*(Name|Department|Type|Reason|Approved\s*By|Handover\s*Done\s*With)\s*:\s*(.*?)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def _normalize_type(raw: str) -> str:
    t = re.sub(r"[\s_-]+", " ", (raw or "").strip().lower())
    if t in ("half day", "half", "hd", "1/2", "0.5"):
        return "half_day"
    if t in ("full day", "full", "leave", "off", "absent", "holiday", "fullday", "day off"):
        return "full_day"
    # Default unknown types to full_day so they still avoid the 2-day penalty once approved
    return "full_day" if t else "full_day"


def _parse_date(d: str, m: str, y: str) -> Optional[str]:
    year = int(y)
    if year < 100:
        year += 2000
    day = int(d)
    month = int(m)
    try:
        return datetime(year, month, day).date().isoformat()
    except ValueError:
        return None


def looks_like_approval_message(body: str) -> bool:
    if not body:
        return False
    lower = body.lower()
    return "name:" in lower and "type:" in lower and ("approved by" in lower or "approved  by" in lower)


def parse_approval_message(body: str) -> Optional[dict]:
    """Return structured approval or None if pattern does not match."""
    if not body or not looks_like_approval_message(body):
        return None

    date_iso = None
    for m in _DATE_RE.finditer(body):
        # Prefer the first standalone date line near the top
        date_iso = _parse_date(m.group(1), m.group(2), m.group(3))
        if date_iso:
            break
    if not date_iso:
        return None

    fields: dict[str, str] = {}
    for m in _FIELD_RE.finditer(body):
        key = re.sub(r"\s+", " ", m.group(1).strip().lower())
        fields[key] = m.group(2).strip()

    name = fields.get("name", "").strip()
    if not name:
        return None

    leave_type = _normalize_type(fields.get("type", ""))
    return {
        "date": date_iso,
        "name": name,
        "department": fields.get("department", "").strip(),
        "type": leave_type,
        "type_raw": fields.get("type", "").strip(),
        "reason": fields.get("reason", "").strip(),
        "approved_by": fields.get("approved by", "").strip(),
        "handover": fields.get("handover done with", "").strip(),
    }
