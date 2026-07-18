"""Sync AiFace getuserlist → Salary Box employees + PIN map.

Creates stub salon employees for new scanner users so attendance can map
immediately. Admin later fills phone + monthly salary in Settings.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Any

import requests

from utils.scanner_auto_map import (
    load_scanner_id_map,
    match_employee_by_name,
    save_scanner_id_map,
)

LOG = logging.getLogger("scanner_user_sync")

SKIP_NAMES = {"", "1", "2", "4", "22", "100", "test", "demo", "admin"}
PENDING_PHONE_PREFIX = "pending-"
DEFAULT_BRANCH = "Salon"
DEFAULT_DEPT = "Salon"
DEFAULT_DESIGNATION = "Pending details"


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def _pending_phone(pin: str) -> str:
    return f"{PENDING_PHONE_PREFIX}{pin}"


def is_pending_employee(emp: dict | None) -> bool:
    if not emp:
        return False
    phone = str(emp.get("phone") or "").strip().lower()
    designation = str(emp.get("designation") or "").strip().lower()
    salary = emp.get("monthly_salary")
    try:
        salary_n = float(salary) if salary not in (None, "") else 0.0
    except (TypeError, ValueError):
        salary_n = 0.0
    return phone.startswith(PENDING_PHONE_PREFIX) or designation == "pending details" or salary_n <= 0


def _device_api_url() -> str:
    base = (os.getenv("AIFACE_BASE_URL") or "").strip().rstrip("/")
    if base:
        return f"{base}/api"
    ip = (os.getenv("AIFACE_IP") or "192.168.1.200").strip()
    port = int(os.getenv("AIFACE_PORT") or "80")
    if port == 80:
        return f"http://{ip}/api"
    return f"http://{ip}:{port}/api"


def fetch_scanner_users(
    *,
    password: str | None = None,
    timeout: int = 25,
) -> list[dict[str, Any]]:
    """Paginate getuserlist (stn=true). Returns [{pin, name, face}, ...]."""
    password = (password or os.getenv("AIFACE_WEB_PASSWORD") or "123").strip()
    url = _device_api_url()
    users: list[dict[str, Any]] = []
    seen: set[str] = set()
    cursor: int | None = None
    total = None

    for _ in range(40):
        payload: dict[str, Any] = {
            "password": password,
            "cmd": "getuserlist",
            "stn": True,
        }
        if cursor is not None:
            payload["from"] = cursor

        response = requests.post(url, json=payload, timeout=timeout)
        response.raise_for_status()
        data = response.json()
        if data.get("result") is not True or data.get("ret") != "getuserlist":
            raise RuntimeError(f"getuserlist failed: {data}")

        if total is None:
            try:
                total = int(data.get("count") or 0)
            except (TypeError, ValueError):
                total = 0

        records = data.get("record") or []
        if not records:
            break

        for row in records:
            pin = str(row.get("id") or "").strip()
            name = str(row.get("name") or "").strip()
            if not pin or pin in seen:
                continue
            seen.add(pin)
            users.append(
                {
                    "pin": pin,
                    "name": name,
                    "face": int(row.get("face") or 0),
                    "admin": int(row.get("admin") or 0),
                }
            )

        try:
            nxt = int(data.get("to"))
        except (TypeError, ValueError):
            break
        if cursor is not None and nxt <= cursor:
            break
        cursor = nxt
        if total and len(users) >= total:
            break

    return users


def sync_users_from_scanner(
    *,
    branch: str = DEFAULT_BRANCH,
    create_missing: bool = True,
) -> dict[str, Any]:
    """
    Pull scanner users and:
    - map PIN → existing employee by name when possible
    - create stub employees (pending phone/salary) for new names
    - persist salon_scanner_id_map
    """
    from models.sheets import EmployeeSheet

    device_users = fetch_scanner_users()
    mapping = load_scanner_id_map()
    mapped = 0
    created = 0
    skipped = 0
    already = 0
    created_names: list[str] = []

    for u in device_users:
        pin = u["pin"]
        name = u["name"]
        if not name or _norm(name) in SKIP_NAMES or _norm(name).isdigit():
            skipped += 1
            continue

        if pin in mapping:
            emp = EmployeeSheet.get_by_id(mapping[pin])
            if emp:
                already += 1
                continue

        emp = match_employee_by_name(name, branch)
        if emp:
            mapping[pin] = int(emp["id"])
            mapped += 1
            continue

        if not create_missing:
            skipped += 1
            continue

        phone = _pending_phone(pin)
        if EmployeeSheet.get_by_phone(phone):
            # Stub already exists from prior sync — just map
            existing = EmployeeSheet.get_by_phone(phone)
            if existing:
                mapping[pin] = int(existing["id"])
                already += 1
                continue

        try:
            new = EmployeeSheet.create(
                name=name,
                phone=phone,
                role="employee",
                department=DEFAULT_DEPT,
                branch=branch,
                designation=DEFAULT_DESIGNATION,
            )
            EmployeeSheet.update(new["id"], {"monthly_salary": 0})
            mapping[pin] = int(new["id"])
            created += 1
            created_names.append(name)
        except ValueError as exc:
            LOG.warning("skip create pin=%s name=%s: %s", pin, name, exc)
            skipped += 1

    if mapped or created:
        save_scanner_id_map(mapping)

    summary = {
        "device_users": len(device_users),
        "mapped_existing": mapped,
        "created_stubs": created,
        "already_linked": already,
        "skipped": skipped,
        "map_size": len(mapping),
        "created_names": created_names[:20],
    }
    LOG.info(
        "Scanner user sync: device=%s created=%s mapped=%s linked=%s skipped=%s",
        summary["device_users"],
        created,
        mapped,
        already,
        skipped,
    )
    return summary
