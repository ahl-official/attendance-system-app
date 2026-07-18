"""WAHA HTTP helpers — send texts to groups or admin chats."""
from __future__ import annotations

import json
import logging
import os
import re
import urllib.error
import urllib.request
from typing import Optional

from utils.waha_config import get_waha_settings

logger = logging.getLogger("uvicorn.error")


def phone_to_chat_id(phone: str) -> Optional[str]:
    """Normalize Indian mobile to WhatsApp chat id (e.g. 9198…@c.us)."""
    digits = re.sub(r"\D+", "", str(phone or ""))
    if not digits:
        return None
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[1:]
    if len(digits) == 10:
        digits = "91" + digits
    if len(digits) < 11 or len(digits) > 15:
        return None
    return f"{digits}@c.us"


def send_text(chat_id: str, text: str) -> Optional[dict]:
    settings = get_waha_settings()
    if not settings["base_url"] or not settings["api_key"] or not chat_id:
        logger.warning("WAHA send skipped — missing base_url/api_key/chat_id")
        return None
    url = f"{settings['base_url']}/api/sendText"
    payload = json.dumps({
        "session": settings["session"],
        "chatId": chat_id,
        "text": text,
    }).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        method="POST",
        headers={
            "X-Api-Key": settings["api_key"],
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Cloudflare on waha.* blocks default Python UA (Error 1010)
            "User-Agent": "Mozilla/5.0 (compatible; SalaryBox/1.0; +https://hairscalptradingco.com)",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return json.loads(raw) if raw else {"ok": True}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")[:300]
        logger.error("WAHA sendText failed %s: %s", exc.code, body)
        return None
    except Exception as exc:
        logger.exception("WAHA sendText error: %s", exc)
        return None


def send_group_text(chat_id: str, text: str) -> Optional[dict]:
    return send_text(chat_id, text)


def admin_chat_ids() -> list[str]:
    """Chat IDs for leave alerts: WA_ADMIN_NUMBERS + employees with role=admin."""
    ids: list[str] = []
    seen: set[str] = set()

    raw = os.environ.get("WA_ADMIN_NUMBERS") or ""
    for part in re.split(r"[,;\s]+", raw):
        cid = phone_to_chat_id(part) if part else None
        if cid and cid not in seen:
            seen.add(cid)
            ids.append(cid)

    try:
        from models.sheets import EmployeeSheet
        for emp in EmployeeSheet.all():
            if str(emp.get("role") or "").lower() != "admin":
                continue
            cid = phone_to_chat_id(str(emp.get("phone") or ""))
            if cid and cid not in seen:
                seen.add(cid)
                ids.append(cid)
    except Exception as exc:
        logger.warning("Could not load admin employees for WA: %s", exc)

    return ids


def notify_admins_leave_request(leave: dict) -> dict:
    """DM admins only when an employee applies for leave (not the group)."""
    settings = get_waha_settings()
    dates = leave.get("dates") or []
    if isinstance(dates, str):
        dates = [dates]
    date_line = ", ".join(str(d) for d in dates) if dates else "—"
    leave_type = str(leave.get("leave_type") or "single").strip().lower()
    type_label = "multiple days" if leave_type == "multiple" else "single day"
    msg = (
        f"📋 *Leave request*\n"
        f"Name: {leave.get('emp_name') or '—'}\n"
        f"Branch: {leave.get('branch') or '—'}\n"
        f"Type: {type_label}\n"
        f"Date(s): {date_line}\n"
        f"Reason: {leave.get('reason') or '—'}\n"
        f"Status: {leave.get('status') or 'pending'}"
    )

    sent = []
    failed = []
    admins = admin_chat_ids()
    if not admins:
        logger.warning("Leave WA notify: no admin phone numbers found")
        return {"sent": [], "failed": [], "error": "no_admin_phones", "message_preview": msg[:120]}

    for cid in admins:
        ok = send_text(cid, msg)
        (sent if ok else failed).append(cid)

    return {"sent": sent, "failed": failed, "message_preview": msg[:120]}
