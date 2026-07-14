"""Auto-build scanner PIN → employee ID map from device user names."""

import json
import re

from models.sheets import EmployeeSheet, SettingsSheet


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def load_scanner_id_map() -> dict[str, int]:
    raw = SettingsSheet.get_all().get("salon_scanner_id_map", "{}")
    try:
        data = json.loads(raw) if isinstance(raw, str) else {}
    except json.JSONDecodeError:
        return {}
    out: dict[str, int] = {}
    for pin, emp_id in data.items():
        try:
            out[str(pin).strip()] = int(emp_id)
        except (TypeError, ValueError):
            continue
    return out


def save_scanner_id_map(mapping: dict[str, int]) -> None:
    SettingsSheet.set("salon_scanner_id_map", json.dumps(mapping))


def match_employee_by_name(name: str, branch: str = "Salon") -> dict | None:
    target = _norm(name)
    if not target:
        return None
    employees = EmployeeSheet.all(branch=branch)
    for emp in employees:
        if _norm(emp.get("name", "")) == target:
            return emp
    for emp in employees:
        ename = _norm(emp.get("name", ""))
        if target in ename or ename in target:
            return emp
    return None


def auto_map_users(users: list[dict], branch: str = "Salon") -> dict:
    """
    users: [{scanner_user_id/pin, name}, ...]
    Returns merged mapping and saves to settings.
    """
    mapping = load_scanner_id_map()
    added = 0
    for u in users:
        pin = str(u.get("scanner_user_id") or u.get("pin") or "").strip()
        name = u.get("name") or ""
        if not pin or not name:
            continue
        if pin in mapping:
            continue
        emp = match_employee_by_name(name, branch)
        if emp:
            mapping[pin] = int(emp["id"])
            added += 1
    if added:
        save_scanner_id_map(mapping)
    return {"added": added, "total": len(mapping), "mapping": mapping}


def auto_map_pin_name(pin: str, name: str, branch: str = "Salon") -> dict | None:
    """Map one scanner user on the fly during punch ingest."""
    pin = str(pin or "").strip()
    if not pin or not name:
        return None
    mapping = load_scanner_id_map()
    if pin in mapping:
        return EmployeeSheet.get_by_id(mapping[pin])
    emp = match_employee_by_name(name, branch)
    if emp:
        mapping[pin] = int(emp["id"])
        save_scanner_id_map(mapping)
        return emp
    return None
