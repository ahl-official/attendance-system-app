"""WAHA / WhatsApp automation settings from environment."""
from __future__ import annotations

import os
from functools import lru_cache


@lru_cache(maxsize=1)
def get_waha_settings() -> dict:
    mode = (os.environ.get("WA_MODE") or os.environ.get("MODE") or "TEST").strip().upper()
    if mode not in ("TEST", "PROD"):
        mode = "TEST"
    return {
        "mode": mode,
        "base_url": (os.environ.get("WAHA_BASE_URL") or "").rstrip("/"),
        "api_key": os.environ.get("WAHA_API_KEY") or "",
        "session": os.environ.get("WAHA_SESSION") or "ahlaiteam",
        "sender_number": os.environ.get("SENDER_NUMBER") or "",
        "live_group_name": os.environ.get("LIVE_GROUP_NAME") or "AESTHETIQUE ATTENDENCE",
        "live_group_id": os.environ.get("LIVE_GROUP_ID") or "",
        "test_group_id": os.environ.get("TEST_GROUP_ID") or os.environ.get("LIVE_GROUP_ID") or "",
        "timezone": os.environ.get("TIMEZONE") or "Asia/Kolkata",
        "webhook_secret": os.environ.get("WA_WEBHOOK_SECRET") or "",
        # In PROD: unapproved off/half-day costs 2 deduction days
        "unapproved_penalty_days": float(os.environ.get("WA_UNAPPROVED_PENALTY_DAYS") or "2"),
    }


def active_group_id(settings: dict | None = None) -> str:
    s = settings or get_waha_settings()
    if s["mode"] == "TEST":
        return s["test_group_id"] or s["live_group_id"]
    return s["live_group_id"] or s["test_group_id"]
