"""
Build scanner ID → employee ID map from AiFace User View export.

1. In AiFace software: User Mgt → User view → Save as Excel
2. Run:
     python bridge/build_scanner_map.py users.xlsx
     python bridge/build_scanner_map.py users.xlsx --upload

Matches scanner Name column to Salon employees in Google Sheet by name.
"""

import argparse
import json
import os
import re
import sys
import urllib.request
from pathlib import Path

try:
    import openpyxl
except ImportError:
    openpyxl = None

API_BASE = os.environ.get("SALARYBOX_API", "http://103.204.169.245:8002/api").rstrip("/")
ADMIN_PHONE = os.environ.get("ADMIN_PHONE", "9930068840")


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def read_users_xlsx(path: Path) -> list[dict]:
    if not openpyxl:
        raise SystemExit("pip install openpyxl")
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    header = [str(c or "").strip().lower() for c in rows[0]]
    id_idx = next((i for i, h in enumerate(header) if h in ("id", "userid", "user id", "pin")), 0)
    name_idx = next((i for i, h in enumerate(header) if h in ("name", "user name", "employee")), 1)

    users = []
    for row in rows[1:]:
        if not row:
            continue
        uid = row[id_idx] if id_idx < len(row) else None
        name = row[name_idx] if name_idx < len(row) else None
        if uid is None or not name:
            continue
        users.append({"scanner_id": str(uid).strip(), "name": str(name).strip()})
    return users


def api_login() -> str:
    body = json.dumps({"phone": ADMIN_PHONE}).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/auth/login",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))["token"]


def api_get_employees(token: str) -> list[dict]:
    req = urllib.request.Request(
        f"{API_BASE}/employees/?branch=Salon",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def api_upload_map(token: str, mapping: dict) -> None:
    body = json.dumps({"mapping": mapping}).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}/settings/scanner-map",
        data=body,
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8"))


def build_map(users: list[dict], employees: list[dict]) -> tuple[dict, list]:
    by_name = {norm(e["name"]): e for e in employees}
    mapping = {}
    unmatched = []

    for u in users:
        key = norm(u["name"])
        emp = by_name.get(key)
        if not emp:
            for ename, e in by_name.items():
                if key in ename or ename in key:
                    emp = e
                    break
        if emp:
            mapping[u["scanner_id"]] = int(emp["id"])
        else:
            unmatched.append(u)
    return mapping, unmatched


def main():
    parser = argparse.ArgumentParser(description="Build AiFace scanner ID map")
    parser.add_argument("xlsx", help="User view Excel export from AiFace software")
    parser.add_argument("--upload", action="store_true", help="Upload map to production API")
    args = parser.parse_args()

    users = read_users_xlsx(Path(args.xlsx))
    print(f"Scanner users: {len(users)}")

    token = api_login()
    employees = api_get_employees(token)
    print(f"Salon employees in sheet: {len(employees)}")

    mapping, unmatched = build_map(users, employees)
    print(f"Matched: {len(mapping)}, Unmatched: {len(unmatched)}")

    out = Path("bridge/scanner_id_map.json")
    out.write_text(json.dumps(mapping, indent=2), encoding="utf-8")
    print(f"Saved → {out}")

    if unmatched:
        print("\nUnmatched scanner users (fix names in sheet or scanner):")
        for u in unmatched[:20]:
            print(f"  ID {u['scanner_id']}: {u['name']}")
        if len(unmatched) > 20:
            print(f"  ... and {len(unmatched) - 20} more")

    if args.upload:
        api_upload_map(token, {k: int(v) for k, v in mapping.items()})
        print("Uploaded to Google Sheet settings (salon_scanner_id_map)")


if __name__ == "__main__":
    main()
