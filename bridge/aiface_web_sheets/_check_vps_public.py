"""Check VPS scanner path without printing secrets."""
from __future__ import annotations

import os
import requests

HOST = "103.204.169.245"
SN = "AYTD26044332"
SECRET = "sb-map-raw-7f3a9c2e1d4b"


def main() -> None:
    for port in (8002, 8001):
        r = requests.get(f"http://{HOST}:{port}/iclock/getrequest?SN={SN}", timeout=15)
        print(f"iclock:{port}", r.status_code, repr(r.text[:40]))

    h = requests.get(f"http://{HOST}:8002/api/health", timeout=15)
    print("health", h.status_code, h.json().get("status"), h.json().get("tabs", [])[-3:])

    m = requests.post(
        f"http://{HOST}:8002/api/attendance/map-raw-internal",
        headers={"X-Map-Secret": SECRET},
        timeout=120,
    )
    print("map", m.status_code, m.text[:300])


if __name__ == "__main__":
    main()
