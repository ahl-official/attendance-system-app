"""Admin salary deductions with reasons."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from models.sheets import DeductionSheet, EmployeeSheet
from utils.auth import require_admin

router = APIRouter()


class DeductionCreate(BaseModel):
    emp_id: int
    amount: float
    reason: str
    date: str  # YYYY-MM-DD


@router.get("")
@router.get("/")
def list_deductions(
    month: Optional[str] = None,
    emp_id: Optional[int] = None,
    current_user: dict = Depends(require_admin),
):
    return DeductionSheet.all(month=month or "", emp_id=emp_id)


@router.post("")
@router.post("/")
def create_deduction(body: DeductionCreate, current_user: dict = Depends(require_admin)):
    if body.amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be positive")
    reason = (body.reason or "").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="Reason is required")
    emp = EmployeeSheet.get_by_id(body.emp_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    date_str = body.date.strip()
    if len(date_str) < 10:
        raise HTTPException(status_code=400, detail="Invalid date")
    return DeductionSheet.create(
        emp_id=int(emp["id"]),
        emp_name=str(emp.get("name") or ""),
        amount=body.amount,
        reason=reason,
        deduction_date=date_str[:10],
        created_by=str(current_user.get("name") or current_user.get("phone") or "admin"),
    )


@router.delete("/{deduction_id}")
def delete_deduction(deduction_id: int, current_user: dict = Depends(require_admin)):
    if not DeductionSheet.delete(deduction_id):
        raise HTTPException(status_code=404, detail="Deduction not found")
    return {"success": True}
