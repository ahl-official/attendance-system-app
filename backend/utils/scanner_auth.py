"""Authenticate face-scanner / LAN bridge requests."""

import os
from fastapi import HTTPException, Request

from utils.client_ip import get_client_ip
from utils.wifi_lock import is_office_ip_allowed


def _scanner_api_key() -> str:
    return os.environ.get("SCANNER_API_KEY", "").strip()


def verify_scanner_request(request: Request, api_key: str, allowed_ips: str = "") -> None:
    expected = _scanner_api_key()
    if not expected:
        raise HTTPException(
            status_code=503,
            detail="Scanner not configured. Set SCANNER_API_KEY on the server.",
        )
    if not api_key or api_key != expected:
        raise HTTPException(status_code=401, detail="Invalid scanner API key")

    if allowed_ips:
        client_ip = get_client_ip(request)
        if not is_office_ip_allowed(client_ip, allowed_ips):
            raise HTTPException(
                status_code=403,
                detail=f"Scanner IP not allowed: {client_ip}",
            )
