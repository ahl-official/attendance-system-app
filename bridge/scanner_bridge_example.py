"""
Example LAN bridge: forward face-scanner events to the Salary Box API.

Run on a PC at the salon (same network as the face scanner).
Configure SCANNER_API_KEY on the VPS and match it here.

Usage:
  set SALARYBOX_API=http://103.204.169.245:8002/api
  set SCANNER_API_KEY=your-secret
  python scanner_bridge_example.py --emp-id 42
  python scanner_bridge_example.py --phone 9967947422 --punch-type auto
"""

import argparse
import json
import os
import urllib.request

API_BASE = os.environ.get("SALARYBOX_API", "http://103.204.169.245:8002/api").rstrip("/")
API_KEY = os.environ.get("SCANNER_API_KEY", "")


def post_scanner_event(emp_id=None, phone=None, scanner_user_id=None, punch_type="auto"):
    if not API_KEY:
        raise SystemExit("Set SCANNER_API_KEY environment variable")

    body = {
        "api_key": API_KEY,
        "branch": "Salon",
        "punch_type": punch_type,
    }
    if emp_id is not None:
        body["emp_id"] = emp_id
    if phone:
        body["phone"] = phone
    if scanner_user_id:
        body["scanner_user_id"] = scanner_user_id

    req = urllib.request.Request(
        f"{API_BASE}/attendance/scanner",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Forward a scanner punch to Salary Box")
    parser.add_argument("--emp-id", type=int)
    parser.add_argument("--phone")
    parser.add_argument("--scanner-user-id")
    parser.add_argument("--punch-type", default="auto", choices=["auto", "in", "out"])
    args = parser.parse_args()

    if not args.emp_id and not args.phone and not args.scanner_user_id:
        raise SystemExit("Provide --emp-id, --phone, or --scanner-user-id")

    result = post_scanner_event(
        emp_id=args.emp_id,
        phone=args.phone,
        scanner_user_id=args.scanner_user_id,
        punch_type=args.punch_type,
    )
    print(json.dumps(result, indent=2))
