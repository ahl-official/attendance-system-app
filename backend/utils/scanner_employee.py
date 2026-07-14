"""Resolve scanner device user ID / name to employee records."""

from typing import Optional

from fastapi import HTTPException
from models.sheets import EmployeeSheet
from utils.scanner_auto_map import auto_map_pin_name, load_scanner_id_map
from utils.scanner_user_cache import name_for_pin


def _scanner_id_map() -> dict[str, int]:
    return load_scanner_id_map()


def resolve_scanner_employee(
    *,
    emp_id: Optional[int] = None,
    phone: Optional[str] = None,
    scanner_user_id: Optional[str] = None,
    name: Optional[str] = None,
    branch: str = "Salon",
) -> dict:
    if emp_id:
        emp = EmployeeSheet.get_by_id(emp_id)
        if emp:
            return emp

    if phone:
        emp = EmployeeSheet.get_by_phone(phone.strip())
        if emp:
            return emp

    pin = str(scanner_user_id or "").strip()
    if pin:
        mapping = _scanner_id_map()
        if pin in mapping:
            emp = EmployeeSheet.get_by_id(mapping[pin])
            if emp:
                return emp
        # Do NOT fall back to employee sheet id == PIN (wrong person risk)

    if name:
        target = name.strip().lower()
        for emp in EmployeeSheet.all(branch=branch):
            if str(emp.get("name", "")).strip().lower() == target:
                return emp
        for emp in EmployeeSheet.all(branch=branch):
            if target in str(emp.get("name", "")).strip().lower():
                return emp

    # Automated: use device user cache + auto-map by name
    if pin and not name:
        name = name_for_pin(pin)
    if pin and name:
        emp = auto_map_pin_name(pin, name, branch)
        if emp:
            return emp

    raise HTTPException(
        status_code=404,
        detail=f"No salon employee found for scanner ID={scanner_user_id or '?'} name={name or '?'}",
    )
