"""Reproduce staff list API failure."""
from __future__ import annotations

import json
import urllib.error
import urllib.request

BASE = "https://103.204.169.245.sslip.io"


def call(method: str, path: str, token: str | None = None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(BASE + path, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            raw = r.read().decode("utf-8", "replace")
            print(f"OK  {method} {path} -> {r.status} len={len(raw)}")
            try:
                data = json.loads(raw)
            except Exception:
                print(raw[:300])
                return None
            if isinstance(data, list):
                print(f"    list count={len(data)}")
            elif isinstance(data, dict):
                print(f"    keys={list(data.keys())[:8]} detail={data.get('detail')}")
            return data
    except urllib.error.HTTPError as e:
        print(f"FAIL {method} {path} -> {e.code} {e.read().decode('utf-8', 'replace')[:400]}")
        return None
    except Exception as e:
        print(f"FAIL {method} {path} -> {e}")
        return None


def main() -> None:
    login = call("POST", "/api/auth/login")
    # fix: need body
    req = urllib.request.Request(
        BASE + "/api/auth/login",
        data=json.dumps({"phone": "7021247525"}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as r:
        token = json.loads(r.read().decode())["token"]
    print("token ok")

    for path in [
        "/api/employees",
        "/api/employees/",
        "/api/employees/branches/all",
        "/api/employees/departments/all",
    ]:
        call("GET", path, token=token)


if __name__ == "__main__":
    main()
