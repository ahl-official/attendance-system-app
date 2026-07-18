from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from models.sheets import EmployeeSheet, SettingsSheet
from utils.auth import require_admin
from utils.salary_calculator import compute_employee_payroll, compute_monthly_payroll, get_payroll_settings

router = APIRouter()


class PayrollSettingsUpdate(BaseModel):
    late_buffer_minutes: Optional[int] = None
    late_free_allowance: Optional[int] = None
    ot_multiplier: Optional[float] = None  # ignored in v3; kept for compat
    late_half_day_fraction: Optional[float] = None


class EmployeeSalaryUpdate(BaseModel):
    monthly_salary: Optional[float] = None
    prev_ot_hours: Optional[int] = None
    prev_ot_minutes: Optional[int] = None


class ApplyBalanceOt(BaseModel):
    """Save this month's balance OT as the employee's carry-forward for next month."""
    year: int
    month: int


@router.get("/settings")
def payroll_settings(current_user: dict = Depends(require_admin)):
    return get_payroll_settings()


@router.put("/settings")
def update_payroll_settings(body: PayrollSettingsUpdate, current_user: dict = Depends(require_admin)):
    if body.late_buffer_minutes is not None:
        SettingsSheet.set("payroll_late_buffer_minutes", str(max(0, int(body.late_buffer_minutes))))
    if body.late_free_allowance is not None:
        SettingsSheet.set("payroll_late_free_allowance", str(max(0, int(body.late_free_allowance))))
    return get_payroll_settings()


@router.get("/monthly")
def monthly_payroll(
    year: int,
    month: int,
    branch: Optional[str] = None,
    department: Optional[str] = None,
    current_user: dict = Depends(require_admin),
):
    if month < 1 or month > 12:
        raise HTTPException(status_code=400, detail="Invalid month")
    return compute_monthly_payroll(
        year,
        month,
        branch=branch or "",
        department=department or "",
    )


@router.get("/employee/{emp_id}")
def employee_payroll(
    emp_id: int,
    year: int,
    month: int,
    current_user: dict = Depends(require_admin),
):
    emp = EmployeeSheet.get_by_id(emp_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    return compute_employee_payroll(emp, year, month, SettingsSheet.get_all())


@router.put("/employee/{emp_id}/salary")
def set_employee_salary(
    emp_id: int,
    body: EmployeeSalaryUpdate,
    current_user: dict = Depends(require_admin),
):
    fields = {}
    if body.monthly_salary is not None:
        if body.monthly_salary < 0:
            raise HTTPException(status_code=400, detail="Salary cannot be negative")
        fields["monthly_salary"] = round(float(body.monthly_salary), 2)
    if body.prev_ot_hours is not None:
        fields["prev_ot_hours"] = max(0, int(body.prev_ot_hours))
    if body.prev_ot_minutes is not None:
        fields["prev_ot_minutes"] = max(0, min(59, int(body.prev_ot_minutes)))
    if not fields:
        raise HTTPException(status_code=400, detail="No salary or OT fields to update")
    updated = EmployeeSheet.update(emp_id, fields)
    if not updated:
        raise HTTPException(status_code=404, detail="Employee not found")
    return {
        "success": True,
        "emp_id": emp_id,
        "monthly_salary": updated.get("monthly_salary", fields.get("monthly_salary")),
        "prev_ot_hours": updated.get("prev_ot_hours", fields.get("prev_ot_hours", 0)),
        "prev_ot_minutes": updated.get("prev_ot_minutes", fields.get("prev_ot_minutes", 0)),
    }


@router.post("/employee/{emp_id}/apply-balance-ot")
def apply_balance_ot(
    emp_id: int,
    body: ApplyBalanceOt,
    current_user: dict = Depends(require_admin),
):
    """Carry this month's balance OT into prev_ot_* for next month."""
    emp = EmployeeSheet.get_by_id(emp_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    result = compute_employee_payroll(emp, body.year, body.month, SettingsSheet.get_all())
    hours = result.get("balance_ot_hours", 0)
    mins = result.get("balance_ot_minutes", 0)
    updated = EmployeeSheet.update(emp_id, {
        "prev_ot_hours": hours,
        "prev_ot_minutes": mins,
    })
    if not updated:
        raise HTTPException(status_code=404, detail="Employee not found")
    return {
        "success": True,
        "emp_id": emp_id,
        "prev_ot_hours": hours,
        "prev_ot_minutes": mins,
        "message": f"Saved carry-forward OT: {hours}h {mins}m",
    }
