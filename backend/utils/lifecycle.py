"""Employee lifecycle milestones from joining_date."""

from __future__ import annotations

from calendar import monthrange
from datetime import date, timedelta
from typing import Any, Optional

MILESTONES = (
    "15_days",
    "1_month",
    "3_months",
    "6_months",
    "1_year",
)

MILESTONE_LABELS = {
    "15_days": "15 days",
    "1_month": "1 month",
    "3_months": "3 months",
    "6_months": "6 months",
    "1_year": "1 year",
}


def _add_months(d: date, months: int) -> date:
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    last = monthrange(y, m)[1]
    return date(y, m, min(d.day, last))


def parse_joining_date(emp: dict) -> Optional[date]:
    raw = str(emp.get("joining_date") or "").strip()
    if raw:
        try:
            return date.fromisoformat(raw[:10])
        except ValueError:
            pass
    created = str(emp.get("created_at") or "").strip()
    if created:
        try:
            return date.fromisoformat(created[:10])
        except ValueError:
            pass
    return None


def _cycle_milestone(join: date, key: str, cycle_year: int) -> date:
    """Milestones relative to joining date; after year 1, restart from anniversary."""
    if cycle_year == 0:
        if key == "15_days":
            return join + timedelta(days=15)
        if key == "1_month":
            return _add_months(join, 1)
        if key == "3_months":
            return _add_months(join, 3)
        if key == "6_months":
            return _add_months(join, 6)
        return _add_months(join, 12)
    anniversary = _add_months(join, 12 * cycle_year)
    if key == "15_days":
        return anniversary + timedelta(days=15)
    if key == "1_month":
        return _add_months(anniversary, 1)
    if key == "3_months":
        return _add_months(anniversary, 3)
    if key == "6_months":
        return _add_months(anniversary, 6)
    return _add_months(join, 12 * (cycle_year + 1))


def employee_milestones(
    emp: dict,
    today: Optional[date] = None,
    ahead_days: int = 45,
) -> list[dict[str, Any]]:
    today = today or date.today()
    join = parse_joining_date(emp)
    if not join:
        return []

    years_since = max(0, (today - join).days // 365)
    cycles = range(max(0, years_since - 1), years_since + 2)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for cy in cycles:
        for key in MILESTONES:
            due = _cycle_milestone(join, key, cy)
            if due < join:
                continue
            delta = (due - today).days
            if delta < -14 or delta > ahead_days:
                continue
            stamp = f"{key}:{due.isoformat()}"
            if stamp in seen:
                continue
            seen.add(stamp)
            status = "due" if delta == 0 else ("overdue" if delta < 0 else "upcoming")
            out.append({
                "emp_id": int(emp["id"]),
                "emp_name": emp.get("name"),
                "branch": emp.get("branch"),
                "joining_date": join.isoformat(),
                "milestone": key,
                "label": MILESTONE_LABELS.get(key, key),
                "due_date": due.isoformat(),
                "days_until": delta,
                "status": status,
                "cycle": cy,
            })
    out.sort(key=lambda x: (x["due_date"], x["emp_name"] or ""))
    return out


def all_employee_milestones(
    employees: list[dict],
    today: Optional[date] = None,
) -> list[dict[str, Any]]:
    today = today or date.today()
    rows: list[dict[str, Any]] = []
    for emp in employees:
        rows.extend(employee_milestones(emp, today=today))
    rows.sort(key=lambda x: (x["due_date"], x["emp_name"] or ""))
    return rows
