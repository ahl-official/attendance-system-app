from fastapi import APIRouter, HTTPException, Depends
from pydantic import BaseModel
from typing import Optional, List
from models.sheets import EmployeeSheet, BranchSheet, DeptSheet
from utils.auth import get_current_user, require_admin

router = APIRouter()

class EmployeeCreate(BaseModel):
    name: str
    phone: str
    role: str = "employee"
    department: Optional[str] = None
    branch: Optional[str] = None
    designation: Optional[str] = None
    monthly_salary: Optional[float] = None
    joining_date: Optional[str] = None
    late_monthly_allowance: Optional[int] = None

class EmployeeBulkRow(BaseModel):
    name: str
    phone: str
    role: str = "employee"
    department: Optional[str] = "General"
    branch: Optional[str] = None
    designation: Optional[str] = "Employee"

class EmployeeBulkImport(BaseModel):
    employees: List[EmployeeBulkRow]
    default_branch: Optional[str] = None

class EmployeeUpdate(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    role: Optional[str] = None
    department: Optional[str] = None
    branch: Optional[str] = None
    designation: Optional[str] = None
    monthly_salary: Optional[float] = None
    joining_date: Optional[str] = None
    late_monthly_allowance: Optional[int] = None
    prev_ot_hours: Optional[int] = None
    prev_ot_minutes: Optional[int] = None

@router.get("")
@router.get("/")
def list_employees(
    search: Optional[str] = None,
    department: Optional[str] = None,
    branch: Optional[str] = None,
    current_user: dict = Depends(require_admin),
):
    return EmployeeSheet.all(
        search=search or "",
        department=department or "",
        branch=branch or "",
    )

@router.get("/branches/all")
def list_branches(current_user: dict = Depends(get_current_user)):
    return BranchSheet.all()

@router.get("/departments/all")
def list_departments(current_user: dict = Depends(get_current_user)):
    return DeptSheet.all()

@router.get("/{emp_id}")
def get_employee(emp_id: int, current_user: dict = Depends(get_current_user)):
    if current_user["role"] != "admin" and str(current_user["id"]) != str(emp_id):
        raise HTTPException(status_code=403, detail="Forbidden")
    emp = EmployeeSheet.get_by_id(emp_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Not found")
    return {**emp, "department_name": emp.get("department", ""), "branch_name": emp.get("branch", "")}

@router.post("/bulk")
def bulk_import_employees(body: EmployeeBulkImport, current_user: dict = Depends(require_admin)):
    if not body.employees:
        raise HTTPException(status_code=400, detail="No employees to import")
    if len(body.employees) > 500:
        raise HTTPException(status_code=400, detail="Maximum 500 employees per upload")
    rows = [e.dict() for e in body.employees]
    result = EmployeeSheet.bulk_create(rows, default_branch=body.default_branch or "")
    return {
        "success": True,
        "count": result.get("count", 0),
        "created": result.get("created", []),
        "skipped": result.get("skipped", []),
    }

@router.post("/")
def create_employee(emp: EmployeeCreate, current_user: dict = Depends(require_admin)):
    try:
        new = EmployeeSheet.create(
            name=emp.name, phone=emp.phone, role=emp.role,
            department=emp.department or "", branch=emp.branch or "",
            designation=emp.designation or "",
        )
        extras = {}
        if emp.monthly_salary is not None and emp.monthly_salary >= 0:
            extras["monthly_salary"] = round(emp.monthly_salary, 2)
        if emp.joining_date:
            extras["joining_date"] = emp.joining_date
        if emp.late_monthly_allowance is not None and emp.late_monthly_allowance >= 0:
            extras["late_monthly_allowance"] = int(emp.late_monthly_allowance)
        if extras:
            EmployeeSheet.update(new["id"], extras)
            new = EmployeeSheet.get_by_id(new["id"]) or new
        return {**new, "department_name": new.get("department", ""), "branch_name": new.get("branch", "")}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.put("/{emp_id}")
def update_employee(emp_id: int, emp: EmployeeUpdate, current_user: dict = Depends(require_admin)):
    fields = {k: v for k, v in emp.dict().items() if v is not None}
    if "phone" in fields:
        phone = str(fields["phone"]).strip()
        if not phone:
            raise HTTPException(status_code=400, detail="Phone cannot be empty")
        other = EmployeeSheet.get_by_phone(phone)
        if other and int(other["id"]) != int(emp_id):
            raise HTTPException(status_code=400, detail="Phone number already registered")
        fields["phone"] = phone
        # Clearing placeholder after scanner stub import
        if phone and not phone.lower().startswith("pending-"):
            current = EmployeeSheet.get_by_id(emp_id) or {}
            if str(current.get("designation") or "").strip().lower() == "pending details":
                fields.setdefault("designation", "Employee")
    if "monthly_salary" in fields:
        try:
            fields["monthly_salary"] = round(float(fields["monthly_salary"]), 2)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Invalid monthly salary")
        if fields["monthly_salary"] < 0:
            raise HTTPException(status_code=400, detail="Salary cannot be negative")
    if "prev_ot_hours" in fields:
        try:
            fields["prev_ot_hours"] = max(0, int(fields["prev_ot_hours"]))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Invalid OT hours")
    if "prev_ot_minutes" in fields:
        try:
            fields["prev_ot_minutes"] = max(0, min(59, int(fields["prev_ot_minutes"])))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Invalid OT minutes")
    if "late_monthly_allowance" in fields:
        try:
            fields["late_monthly_allowance"] = max(0, int(fields["late_monthly_allowance"]))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="Invalid late allowance")
    updated = EmployeeSheet.update(emp_id, fields)
    if not updated:
        raise HTTPException(status_code=404, detail="Employee not found")
    return {**updated, "department_name": updated.get("department", ""), "branch_name": updated.get("branch", "")}


@router.post("/sync-from-scanner")
def sync_employees_from_scanner(current_user: dict = Depends(require_admin)):
    """Pull SA-A120 user list; create stub salon employees; map scanner PINs."""
    from utils.scanner_user_sync import sync_users_from_scanner

    try:
        return sync_users_from_scanner(branch="Salon", create_missing=True)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Scanner user sync failed: {exc}") from exc

@router.delete("/{emp_id}")
def delete_employee(emp_id: int, current_user: dict = Depends(require_admin)):
    EmployeeSheet.delete(emp_id)
    return {"success": True}
