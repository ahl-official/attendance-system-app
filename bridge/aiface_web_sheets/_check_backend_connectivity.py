"""End-to-end backend connectivity check (public + authenticated)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

BASES = [
    "https://103.204.169.245.sslip.io",
    "http://103.204.169.245:8002",
]


def call(base: str, method: str, path: str, token: str | None = None, data: dict | None = None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(base + path, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8", "replace")
            print(f"OK  {method} {base}{path} -> {r.status} ({len(raw)} bytes)")
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", "replace")[:300]
        print(f"FAIL {method} {base}{path} -> {e.code} {msg}")
        return None
    except Exception as e:
        print(f"FAIL {method} {base}{path} -> {e}")
        return None


def main() -> None:
    for base in BASES:
        print(f"\n=== {base} ===")
        health = call(base, "GET", "/api/health")
        if health:
            print(
                "  sheets=",
                health.get("type"),
                "creds=",
                health.get("creds_configured"),
                "title=",
                health.get("spreadsheet_title"),
            )
        login = call(base, "POST", "/api/auth/login", data={"phone": "7021247525"})
        token = (login or {}).get("token")
        if not token:
            continue
        call(base, "GET", "/api/auth/me", token=token)
        call(base, "GET", "/api/settings/branch/me", token=token)
        call(base, "GET", "/api/attendance/today", token=token)
        call(base, "GET", "/api/employees", token=token)
    print("\nDONE")


if __name__ == "__main__":
    main()
