"""Employee lifecycle milestones + in-app notifications."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional

from models.sheets import EmployeeSheet, NotificationSheet
from utils.auth import get_current_user, require_admin
from utils.lifecycle import all_employee_milestones, employee_milestones

router = APIRouter()


@router.get("/milestones")
def list_milestones(
    ahead_days: int = 45,
    current_user: dict = Depends(require_admin),
):
    employees = EmployeeSheet.all()
    rows = all_employee_milestones(employees)
    # Filter by ahead_days already inside helper; return as-is
    return {
        "today": date.today().isoformat(),
        "count": len(rows),
        "milestones": rows,
    }


@router.get("/milestones/me")
def my_milestones(current_user: dict = Depends(get_current_user)):
    emp = EmployeeSheet.get_by_id(current_user["id"])
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    return {"milestones": employee_milestones(emp)}


@router.post("/milestones/notify-due")
def notify_due_milestones(current_user: dict = Depends(require_admin)):
    """Create in-app notifications for due/overdue milestones (deduped)."""
    employees = EmployeeSheet.all()
    rows = all_employee_milestones(employees)
    created = 0
    for row in rows:
        if row["status"] not in ("due", "overdue"):
            continue
        kind = f"lifecycle:{row['milestone']}"
        title = f"{row['label']} milestone"
        body = (
            f"{row['emp_name']} reaches {row['label']} on {row['due_date']} "
            f"(joined {row['joining_date']})."
        )
        rec = NotificationSheet.create(
            emp_id=int(row["emp_id"]),
            emp_name=str(row["emp_name"] or ""),
            kind=kind,
            title=title,
            body=body,
            due_date=row["due_date"],
        )
        if rec.get("_was_created"):
            created += 1
    return {"created": created, "checked": len(rows)}


@router.get("/notifications")
def list_notifications(
    unread_only: bool = False,
    current_user: dict = Depends(require_admin),
):
    return NotificationSheet.all(unread_only=unread_only)


@router.get("/notifications/me")
def my_notifications(
    unread_only: bool = False,
    current_user: dict = Depends(get_current_user),
):
    return NotificationSheet.all(emp_id=int(current_user["id"]), unread_only=unread_only)


class MarkReadBody(BaseModel):
    notification_id: int


@router.post("/notifications/read")
def mark_notification_read(body: MarkReadBody, current_user: dict = Depends(get_current_user)):
    if not NotificationSheet.mark_read(body.notification_id):
        raise HTTPException(status_code=404, detail="Notification not found")
    return {"success": True}
