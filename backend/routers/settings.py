from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from typing import Optional, List
import json
from models.sheets import SettingsSheet, BranchSheet, DeptSheet, EmployeeSheet
from utils.auth import get_current_user, require_admin
from utils.branch_settings import effective_settings
from utils.attendance_mode import get_attendance_mode
from utils.client_ip import get_client_ip

router = APIRouter()

class CompanySettingsUpdate(BaseModel):
    company_name: Optional[str] = None
    address: Optional[str] = None
    gstin: Optional[str] = None
    office_lat: Optional[float] = None
    office_lng: Optional[float] = None
    radius_meters: Optional[int] = None
    wifi_ip: Optional[str] = None
    wifi_lock_enabled: Optional[int] = None
    standard_shift_hours: Optional[float] = None
    shift_start: Optional[str] = None
    shift_end: Optional[str] = None
    working_days: Optional[List[str]] = None

class BranchCreate(BaseModel):
    name: str

class BranchRulesUpdate(BaseModel):
    office_lat: Optional[float] = None
    office_lng: Optional[float] = None
    radius_meters: Optional[int] = None
    shift_start: Optional[str] = None
    shift_end: Optional[str] = None
    standard_shift_hours: Optional[float] = None
    working_days: Optional[List[str]] = None
    wifi_ip: Optional[str] = None
    wifi_lock_enabled: Optional[int] = None
    late_policy_type: Optional[str] = None
    late_grace_minutes: Optional[int] = None
    late_monthly_allowance: Optional[int] = None

class DeptCreate(BaseModel):
    name: str

class ScannerIdMapUpdate(BaseModel):
    """Map AiFace device user ID (PIN) → employee id in Google Sheet."""
    mapping: dict[str, int]

class ScannerUserRow(BaseModel):
    scanner_id: str
    name: str

class ScannerAutoMapRequest(BaseModel):
    users: List[ScannerUserRow]

@router.put("/scanner-map")
def update_scanner_id_map(body: ScannerIdMapUpdate, current_user: dict = Depends(require_admin)):
    import json
    SettingsSheet.set("salon_scanner_id_map", json.dumps(body.mapping))
    return {"success": True, "count": len(body.mapping)}

@router.get("/scanner-map")
def get_scanner_id_map(current_user: dict = Depends(require_admin)):
    import json
    raw = SettingsSheet.get_all().get("salon_scanner_id_map", "{}")
    try:
        return {"mapping": json.loads(raw) if isinstance(raw, str) else {}}
    except json.JSONDecodeError:
        return {"mapping": {}}


@router.post("/scanner-map/auto")
def auto_build_scanner_map(body: ScannerAutoMapRequest, current_user: dict = Depends(require_admin)):
    """Match AiFace user list (ID + Name) to Salon employees by name."""
    import json
    employees = EmployeeSheet.all(branch="Salon")
    by_name = {}
    for e in employees:
        by_name[e.get("name", "").strip().lower()] = e

    mapping = {}
    unmatched = []
    for u in body.users:
        key = u.name.strip().lower()
        emp = by_name.get(key)
        if not emp:
            for ename, e in by_name.items():
                if key in ename or ename in key:
                    emp = e
                    break
        if emp:
            mapping[str(u.scanner_id).strip()] = int(emp["id"])
        else:
            unmatched.append({"scanner_id": u.scanner_id, "name": u.name})

    SettingsSheet.set("salon_scanner_id_map", json.dumps(mapping))
    return {
        "success": True,
        "matched": len(mapping),
        "unmatched": unmatched,
        "mapping": mapping,
    }


@router.get("/scanner-status")
def scanner_automation_status(current_user: dict = Depends(require_admin)):
    """Live status for Salon face scanner → Google Sheet automation."""
    s = SettingsSheet.get_all()
    raw_map = s.get("salon_scanner_id_map", "{}")
    try:
        mapping = json.loads(raw_map) if isinstance(raw_map, str) else {}
    except json.JSONDecodeError:
        mapping = {}

    last_event = None
    last_error = None
    try:
        if s.get("last_scanner_device_event"):
            last_event = json.loads(s["last_scanner_device_event"])
    except json.JSONDecodeError:
        pass
    try:
        if s.get("last_scanner_error"):
            last_error = json.loads(s["last_scanner_error"])
    except json.JSONDecodeError:
        last_error = s.get("last_scanner_error")

    salon_branch = BranchSheet.get_by_name("Salon")
    salon_settings = effective_settings(s, salon_branch) if salon_branch else s
    mode = get_attendance_mode(salon_settings) if salon_branch else "unknown"

    return {
        "automation": "cloud_push",
        "branch": "Salon",
        "attendance_mode": mode,
        "device_server": "103.204.169.245",
        "device_port": 8002,
        "device_path": "/iclock/cdata",
        "mapped_employees": len(mapping),
        "last_sync": s.get("last_scanner_sync"),
        "last_device_event": last_event,
        "last_error": last_error,
        "setup_steps": [
            "On AiFace device: COMM → Cloud Server → Server: 103.204.169.245, Port: 8002",
            "Server Reg: Yes · Domain: No · HTTPS: Off",
            "Ensure device has internet (Ethernet/WiFi with gateway)",
            "Save → reboot scanner → punches appear in Raw_Attendance / attendance",
        ],
    }

def _parse_settings_response(s: dict) -> dict:
    if "working_days" in s:
        try:
            s["working_days"] = json.loads(s["working_days"])
        except Exception:
            pass
    return s

@router.get("/detected-ip")
def detected_ip(request: Request, current_user: dict = Depends(require_admin)):
    """Return the caller's public IP — use at the office to save WiFi lock settings."""
    client_ip = get_client_ip(request)
    return {
        "ip": client_ip,
        "hint": "Save this IP in WiFi lock, or use a DDNS hostname if your ISP gives a dynamic IP.",
    }

@router.get("/company")
def get_company(current_user: dict = Depends(get_current_user)):
    return _parse_settings_response(SettingsSheet.get_all())

@router.put("/company")
def update_company(body: CompanySettingsUpdate, current_user: dict = Depends(require_admin)):
    updates = {k: v for k, v in body.dict().items() if v is not None}
    if "working_days" in updates:
        updates["working_days"] = json.dumps(updates["working_days"])
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided")
    SettingsSheet.update_many(updates)
    return _parse_settings_response(SettingsSheet.get_all())

@router.get("/branch/me")
def my_branch_settings(current_user: dict = Depends(get_current_user)):
    global_s = SettingsSheet.get_all()
    branch_name = current_user.get("branch", "")
    branch = BranchSheet.get_by_name(branch_name) if branch_name else None
    effective = effective_settings(global_s, branch)
    effective["branch_name"] = branch_name or None
    effective["attendance_mode"] = get_attendance_mode(effective)
    return _parse_settings_response({
        **effective,
        "branch_id": branch.get("id") if branch else None,
        "timezone": global_s.get("timezone", "Asia/Kolkata"),
    })

@router.get("/branch/{branch_name}")
def branch_settings(branch_name: str, current_user: dict = Depends(get_current_user)):
    global_s = SettingsSheet.get_all()
    branch = BranchSheet.get_by_name(branch_name)
    if not branch:
        raise HTTPException(status_code=404, detail="Branch not found")
    effective = effective_settings(global_s, branch)
    effective["branch_name"] = branch["name"]
    effective["attendance_mode"] = get_attendance_mode(effective)
    return _parse_settings_response({
        **effective,
        "branch_id": branch["id"],
        "timezone": global_s.get("timezone", "Asia/Kolkata"),
    })

@router.get("/branches")
def list_branches(current_user: dict = Depends(get_current_user)):
    return BranchSheet.all()

@router.post("/branches")
def add_branch(body: BranchCreate, current_user: dict = Depends(require_admin)):
    try:
        return BranchSheet.create(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/branches/{branch_id}")
def update_branch_rules(
    branch_id: int,
    body: BranchRulesUpdate,
    current_user: dict = Depends(require_admin),
):
    updates = {k: v for k, v in body.dict().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided")
    updated = BranchSheet.update(branch_id, updates)
    if not updated:
        raise HTTPException(status_code=404, detail="Branch not found")
    return updated

@router.delete("/branches/{branch_id}")
def delete_branch(branch_id: int, current_user: dict = Depends(require_admin)):
    branch = BranchSheet.get_by_id(branch_id)
    if not branch:
        raise HTTPException(status_code=404, detail="Branch not found")
    in_use = any(
        str(e.get("branch", "")).lower() == branch["name"].lower()
        for e in EmployeeSheet.all()
    )
    if in_use:
        raise HTTPException(status_code=400, detail="Cannot delete branch assigned to employees")
    BranchSheet.delete(branch_id)
    return {"success": True}

@router.get("/departments")
def list_depts(current_user: dict = Depends(get_current_user)):
    return DeptSheet.all()

@router.post("/departments")
def add_dept(body: DeptCreate, current_user: dict = Depends(require_admin)):
    try:
        return DeptSheet.create(body.name)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.delete("/departments/{dept_id}")
def delete_dept(dept_id: int, current_user: dict = Depends(require_admin)):
    DeptSheet.delete(dept_id)
    return {"success": True}
