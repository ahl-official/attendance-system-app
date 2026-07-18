"""
ZKTeco ADMS server-side command queue (VPS-only path).

The scanner cannot be reached on its LAN IP from the VPS. Instead the device
opens outbound HTTP to the VPS (/iclock/getrequest every few seconds). We reply
with CHECK + DATA QUERY ATTLOG so the VPS requests punches over that same
connection — no salon PC, tunnel, or port-forward required.
"""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))

_lock = threading.Lock()
_next_id = 1
_poll_count = 0
_last_check_at = 0.0


def compose_getrequest_response(sn: str, options_block: str) -> str:
    """Return ADMS options plus pull commands for this device heartbeat."""
    global _next_id, _poll_count, _last_check_at

    with _lock:
        _poll_count += 1
        cmds: list[str] = []
        now = time.time()
        today = datetime.now(IST).strftime("%Y-%m-%d")
        # Also pull yesterday so overnight punches aren't missed after midnight.
        yesterday = (datetime.now(IST) - timedelta(days=1)).strftime("%Y-%m-%d")
        start = f"{yesterday} 00:00:00"
        end = f"{today} 23:59:59"

        # Ask for attendance every ~30s (device Delay~5s → every 6th poll).
        if _poll_count == 1 or _poll_count % 6 == 0:
            cmds.append(
                f"C:{_next_id}:DATA QUERY ATTLOG StartTime={start}\tEndTime={end}"
            )
            _next_id += 1

        # Periodic CHECK keeps Realtime sync alive (~every 2 min).
        if now - _last_check_at >= 120:
            _last_check_at = now
            cmds.append(f"C:{_next_id}:CHECK")
            _next_id += 1

        body = options_block.rstrip("\r\n")
        if cmds:
            body += "\r\n" + "\r\n".join(cmds)
        return body + "\r\n"
