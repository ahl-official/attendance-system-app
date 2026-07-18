#!/usr/bin/env python3
"""Ensure WAHA ahlaiteam session stays WORKING with Salary Box webhook attached.

Runs on VPS via systemd timer. Keeps OneInbox webhook + Salary Box webhook.
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

BASE = (os.environ.get("WAHA_BASE_URL") or "https://waha.hairscalptradingco.com").rstrip("/")
KEY = os.environ.get("WAHA_API_KEY") or ""
SESSION = os.environ.get("WAHA_SESSION") or "ahlaiteam"
SB_WEBHOOK = os.environ.get("WA_WEBHOOK_URL") or "https://103.204.169.245.sslip.io/api/whatsapp/webhook"
SECRET = os.environ.get("WA_WEBHOOK_SECRET") or "sb-wa-hook-7f3a9c2e"
ONEINBOX = os.environ.get("WA_ONEINBOX_WEBHOOK") or (
    "https://oneinbox.hairscalptradingco.com/api/waha/webhook/ahlaiteam"
)


def _req(method: str, path: str, data: dict | None = None) -> dict:
    headers = {
        "X-Api-Key": KEY,
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": "SalaryBox-WAHA-Watchdog/1.0",
    }
    body = json.dumps(data).encode() if data is not None else None
    req = urllib.request.Request(BASE + path, data=body, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read().decode("utf-8", "replace")
        return json.loads(raw) if raw else {}


def desired_webhooks() -> list[dict]:
    return [
        {
            "url": ONEINBOX,
            "events": ["message", "message.any", "message.ack", "message.revoked", "session.status"],
            "retries": {"attempts": 15, "delaySeconds": 2, "policy": "constant"},
        },
        {
            "url": SB_WEBHOOK,
            "events": ["message"],
            "customHeaders": [{"name": "X-Webhook-Secret", "value": SECRET}],
            "retries": {"policy": "constant", "delaySeconds": 2, "attempts": 10},
        },
    ]


def webhooks_ok(session: dict) -> bool:
    hooks = ((session.get("config") or {}).get("webhooks")) or []
    urls = {str(h.get("url") or "") for h in hooks}
    return SB_WEBHOOK in urls and ONEINBOX in urls


def main() -> int:
    if not KEY:
        print("WAHA_API_KEY missing", file=sys.stderr)
        return 1
    try:
        session = _req("GET", f"/api/sessions/{SESSION}")
    except urllib.error.HTTPError as exc:
        print(f"GET session failed: {exc.code}")
        return 1
    except Exception as exc:
        print(f"GET session error: {exc}")
        return 1

    status = session.get("status")
    need_update = not webhooks_ok(session)
    print(f"session={SESSION} status={status} webhooks_ok={not need_update}")

    if need_update or status in ("FAILED", "STOPPED", "SCAN_QR_CODE"):
        payload = {"name": SESSION, "config": {"webhooks": desired_webhooks()}}
        try:
            out = _req("PUT", f"/api/sessions/{SESSION}", payload)
            print("updated webhooks", [h.get("url") for h in ((out.get("config") or {}).get("webhooks") or [])])
            print("new_status", out.get("status"))
        except Exception as exc:
            print(f"PUT failed: {exc}")
            return 1

        # Start if not working
        try:
            again = _req("GET", f"/api/sessions/{SESSION}")
            if again.get("status") != "WORKING":
                _req("POST", f"/api/sessions/{SESSION}/start", {})
                print("start requested")
        except Exception as exc:
            print(f"start note: {exc}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
