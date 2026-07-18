"""WhatsApp (WAHA) webhook — listen for absence approval messages."""
from __future__ import annotations

import logging
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request

from models.sheets import EmployeeSheet, LeaveSheet, WaApprovalSheet
from utils.auth import require_admin
from utils.waha_client import send_group_text
from utils.waha_config import active_group_id, get_waha_settings
from utils.whatsapp_match import match_employee
from utils.whatsapp_parse import looks_like_approval_message, parse_approval_message

router = APIRouter()
logger = logging.getLogger("uvicorn.error")


def _extract_body(payload: dict) -> str:
    body = payload.get("body") or payload.get("text") or ""
    if isinstance(body, dict):
        body = body.get("text") or body.get("body") or ""
    return str(body or "").strip()


def _extract_chat_id(payload: dict) -> str:
    for key in ("from", "to", "chatId", "chat_id"):
        val = payload.get(key)
        if val and str(val).endswith("@g.us"):
            return str(val)
    data = payload.get("_data") if isinstance(payload.get("_data"), dict) else {}
    for key in ("from", "to", "chatId"):
        val = data.get(key)
        if val and str(val).endswith("@g.us"):
            return str(val)
    # Some engines nest remote JID
    remote = (
        ((data.get("id") or {}) if isinstance(data.get("id"), dict) else {}).get("remote")
        or data.get("remoteJid")
        or ""
    )
    if str(remote).endswith("@g.us"):
        return str(remote)
    return str(payload.get("from") or payload.get("to") or "")


def process_incoming_message(
    body: str,
    *,
    message_id: str = "",
    chat_id: str = "",
    reply: bool = True,
) -> dict:
    settings = get_waha_settings()
    parsed = parse_approval_message(body)
    if not parsed:
        return {"handled": False, "reason": "not_approval_pattern"}

    employees = EmployeeSheet.all()
    emp = match_employee(employees, parsed["name"], parsed.get("department") or "")
    match_status = "matched" if emp else "unmatched"
    emp_id = int(emp["id"]) if emp else ""
    emp_name = (emp.get("name") if emp else parsed["name"]) or parsed["name"]

    row = WaApprovalSheet.create({
        "emp_id": emp_id,
        "emp_name": emp_name,
        "date": parsed["date"],
        "type": parsed["type"],
        "type_raw": parsed.get("type_raw") or "",
        "department": parsed.get("department") or "",
        "reason": parsed.get("reason") or "",
        "approved_by": parsed.get("approved_by") or "",
        "handover": parsed.get("handover") or "",
        "message_id": message_id,
        "chat_id": chat_id,
        "raw_body": body,
        "match_status": match_status,
        "mode": settings["mode"],
    })

    mapped = None
    if match_status == "matched" and emp:
        try:
            mapped = LeaveSheet.upsert_whatsapp_approval(
                emp_id=int(emp["id"]),
                emp_name=emp_name,
                branch=str(emp.get("branch") or emp.get("branch_name") or ""),
                date_iso=parsed["date"],
                wa_type=parsed["type"],
                reason=parsed.get("reason") or "",
                approved_by=parsed.get("approved_by") or "",
            )
        except Exception as exc:
            logger.exception("Failed to map WA approval to leave: %s", exc)
            mapped = {"action": "error", "error": str(exc)}

    type_label = "half-day" if parsed["type"] == "half_day" else "full-day"
    branch = str((emp or {}).get("branch") or (emp or {}).get("branch_name") or "")
    is_salon = "salon" in branch.lower()
    if match_status == "matched":
        map_note = ""
        if mapped and mapped.get("action") == "created":
            map_note = "\nMapped → approved leave in app"
        elif mapped and mapped.get("action") == "approved_existing":
            map_note = "\nMapped → existing leave request approved"
        elif mapped and mapped.get("action") == "error":
            map_note = "\n⚠️ Saved for payroll but leave mapping failed"
        msg = (
            f"✅ [{settings['mode']}] Recorded {type_label} for *{emp_name}* on {parsed['date']}\n"
            f"Branch: {branch or '—'} · Reason: {parsed.get('reason') or '—'}\n"
            f"Approved by: {parsed.get('approved_by') or '—'}"
            f"{map_note}"
        )
        if is_salon:
            msg += "\nSalon payroll: approved cut (0.5 / 1 day). Unapproved offs = 2-day cut."
        else:
            msg += "\nNote: WhatsApp pay rules apply to *Salon* only (Back Office unchanged)."
    else:
        msg = (
            f"⚠️ [{settings['mode']}] Could not match employee *{parsed['name']}*\n"
            f"Date {parsed['date']} · {type_label}\n"
            f"Fix the name in Staff or re-post."
        )

    if reply and chat_id:
        send_group_text(chat_id, msg)

    return {
        "handled": True,
        "match_status": match_status,
        "approval": row,
        "mapped_leave": mapped,
        "mode": settings["mode"],
    }


@router.get("/status")
def whatsapp_status(current_user: dict = Depends(require_admin)):
    s = get_waha_settings()
    return {
        "mode": s["mode"],
        "session": s["session"],
        "base_url_set": bool(s["base_url"]),
        "api_key_set": bool(s["api_key"]),
        "active_group_id": active_group_id(s),
        "live_group_name": s["live_group_name"],
        "unapproved_penalty_days": s["unapproved_penalty_days"] if s["mode"] == "PROD" else 1,
        "approvals_tab": "wa_approvals",
    }


@router.get("/approvals")
def list_approvals(
    month: str = "",
    current_user: dict = Depends(require_admin),
):
    return WaApprovalSheet.all(month=month or "", limit=200)


@router.post("/webhook")
async def waha_webhook(
    request: Request,
    x_webhook_secret: Optional[str] = Header(default=None),
    x_api_key: Optional[str] = Header(default=None),
):
    settings = get_waha_settings()
    secret = settings.get("webhook_secret") or ""
    if secret:
        provided = x_webhook_secret or x_api_key or ""
        if provided != secret:
            raise HTTPException(status_code=401, detail="Invalid webhook secret")

    try:
        data: Any = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    event = str(data.get("event") or "")
    if event and event not in ("message", "message.any"):
        return {"ok": True, "ignored": event}

    payload = data.get("payload") if isinstance(data.get("payload"), dict) else data
    if not isinstance(payload, dict):
        return {"ok": True, "ignored": "no_payload"}

    body = _extract_body(payload)
    if not looks_like_approval_message(body):
        return {"ok": True, "ignored": "not_approval"}

    chat_id = _extract_chat_id(payload)
    expected = active_group_id(settings)
    if expected and chat_id and chat_id != expected:
        # Also accept if message is from group stored in _data
        return {"ok": True, "ignored": "wrong_group", "chat_id": chat_id}

    message_id = str(payload.get("id") or payload.get("messageId") or "")
    if message_id and WaApprovalSheet.find_by_message_id(message_id):
        return {"ok": True, "duplicate": True}

    result = process_incoming_message(
        body,
        message_id=message_id,
        chat_id=chat_id or expected,
        reply=True,
    )
    return {"ok": True, **result}


@router.post("/test-parse")
def test_parse(body: dict, current_user: dict = Depends(require_admin)):
    """Admin dry-run: paste a message body to verify parse + match."""
    text = str(body.get("text") or body.get("body") or "")
    return process_incoming_message(text, message_id="", chat_id="", reply=False)
