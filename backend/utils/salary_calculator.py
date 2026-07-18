"""
American Hairline salary calculator v3.0 (app-integrated).

Policy (matches legacy Apps Script calculator):
  - Late buffer: 6 minutes
  - First 6 late days free, then 0.5 day deduction each
  - Half day: worked >= 4.5h and < 9h → 0.5 day deduction
  - Present: worked >= 9h (or >= 4.5h treated as present without half-day status)
  - Worked < 4.5h on a punch day → Absent + minutes go to OT
  - Week-off / holiday work → OT
  - Calendar daily rate = monthly_salary / days_in_month
  - 9 hours OT = 1 OT day; OT offsets absences/late/half deductions
  - Balance OT carries to next month (stored on employee)
"""

from __future__ import annotations

import calendar
from datetime import date
from typing import Any, Optional

from models.sheets import AttendanceSheet, BranchSheet, HolidaySheet, SettingsSheet, DeductionSheet, WaApprovalSheet
from utils.branch_settings import effective_settings
from utils.datetime_utils import parse_timestamp
from utils.holiday_utils import holiday_on_date
from utils.shift_utils import is_week_off, parse_working_days
from utils.late_policy import get_late_policy, evaluate_punch_in_late
from utils.waha_config import get_waha_settings

# v3.0 policy constants
LATE_BUFFER_MINUTES = 6
LATE_FREE_ALLOWANCE = 6
HALF_DAY_MINUTES = 270       # 4.5 hours
FULL_DAY_OT_MINUTES = 540    # 9 hours = 1 OT day
MIN_PRESENT_MINUTES = 270    # < 4.5h → treated as absent + OT


def _parse_num(value, default: float = 0.0) -> float:
    try:
        return float(value if value not in (None, "") else default)
    except (TypeError, ValueError):
        return default


def _parse_salary(value) -> float:
    return round(max(0.0, _parse_num(value)), 2)


def _ot_parts(total_minutes: int) -> dict:
    total_minutes = max(0, int(total_minutes))
    return {
        "hours": total_minutes // 60,
        "minutes": total_minutes % 60,
        "total_minutes": total_minutes,
        "days": total_minutes // FULL_DAY_OT_MINUTES,
    }


def get_payroll_settings() -> dict:
    s = SettingsSheet.get_all()
    late_buffer = int(_parse_num(s.get("payroll_late_buffer_minutes"), LATE_BUFFER_MINUTES))
    late_free = int(_parse_num(s.get("payroll_late_free_allowance"), LATE_FREE_ALLOWANCE))
    return {
        "version": "3.0",
        "late_buffer_minutes": max(0, late_buffer),
        "late_free_allowance": max(0, late_free),
        "half_day_minutes": HALF_DAY_MINUTES,
        "ot_day_minutes": FULL_DAY_OT_MINUTES,
        "min_present_minutes": MIN_PRESENT_MINUTES,
        # kept for API compat (unused in v3 offset model)
        "ot_multiplier": 1.0,
        "late_half_day_fraction": 0.5,
    }


def _day_attendance_map(punches: list[dict], settings: dict) -> dict[str, dict]:
    day_map: dict[str, dict] = {}
    for p in sorted(punches, key=lambda x: x.get("timestamp", "")):
        try:
            d = parse_timestamp(str(p["timestamp"]), settings).date().isoformat()
        except ValueError:
            continue
        if d not in day_map:
            day_map[d] = {"in": None, "out": None}
        if p.get("punch_type") == "in" and not day_map[d]["in"]:
            day_map[d]["in"] = p["timestamp"]
        if p.get("punch_type") == "out":
            day_map[d]["out"] = p["timestamp"]
    return day_map


def _late_minutes(punch_in_ts: str, settings: dict) -> int:
    try:
        punch_dt = parse_timestamp(punch_in_ts, settings)
        start = str(settings.get("shift_start") or "09:00")
        hour, minute = map(int, start.split(":")[:2])
        start_dt = punch_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
        delta = (punch_dt - start_dt).total_seconds()
        return max(0, int(delta // 60)) if delta > 0 else 0
    except Exception:
        return 0


def _prev_ot_minutes(emp: dict) -> int:
    hours = int(_parse_num(emp.get("prev_ot_hours"), 0))
    mins = int(_parse_num(emp.get("prev_ot_minutes"), 0))
    return max(0, hours * 60 + mins)


def compute_employee_payroll(
    emp: dict,
    year: int,
    month: int,
    global_settings: dict,
    payroll_settings: Optional[dict] = None,
    month_holidays: Optional[list[dict]] = None,
) -> dict[str, Any]:
    """v3.0 monthly salary breakdown for one employee."""
    payroll_settings = payroll_settings or get_payroll_settings()
    monthly_salary = _parse_salary(emp.get("monthly_salary"))
    emp_id = int(emp["id"])
    month_name = calendar.month_name[month]
    days_in_month = calendar.monthrange(year, month)[1]

    emp_branch = BranchSheet.get_by_name(emp.get("branch", "")) if emp.get("branch") else None
    emp_settings = effective_settings(global_settings, emp_branch)

    punches = AttendanceSheet.for_employee_month(emp_id, year, month)
    day_map = _day_attendance_map(punches, emp_settings)
    if month_holidays is None:
        month_holidays = HolidaySheet.all(month=f"{year}-{month:02d}")

    late_buffer = payroll_settings["late_buffer_minutes"]
    policy = get_late_policy(emp_settings, emp)
    if policy["type"] == "salon":
        late_free = 0
        late_buffer = 0
    else:
        late_free = int(policy["monthly_allowance"])

    present_days = 0
    absent_days = 0
    half_days = 0
    late_days = 0
    holiday_days = 0
    week_off_days = 0
    unapproved_penalty_days = 0.0
    approved_leave_days = 0.0

    current_ot_minutes = 0
    week_off_ot_minutes = 0

    calculation_steps: list[str] = []
    data_quality_issues: list[str] = []
    holiday_events: list[dict] = []
    absent_dates: list[str] = []
    late_events: list[dict] = []
    overtime_day_events: list[dict] = []

    wa_settings = get_waha_settings()
    branch_name = str(emp.get("branch") or emp.get("branch_name") or "").strip().lower()
    is_salon = (
        "salon" in branch_name
        or str(emp_settings.get("late_policy_type") or "").lower() == "salon"
    )
    # WhatsApp approval + unapproved 2-day cut: Salon only (not Back Office)
    wa_prod = wa_settings.get("mode") == "PROD" and is_salon
    unapproved_cut = float(wa_settings.get("unapproved_penalty_days") or 2)
    approvals = (
        WaApprovalSheet.for_employee_month(emp_id, year, month) if is_salon else {}
    )

    for d in range(1, days_in_month + 1):
        key = f"{year}-{month:02d}-{d:02d}"
        day = date(year, month, d)
        week_off = is_week_off(day, emp_settings)
        holiday = holiday_on_date(month_holidays, emp_id, key)
        info = day_map.get(key)

        worked_minutes = 0
        if info and info.get("in") and info.get("out"):
            try:
                worked_minutes = int(
                    (
                        parse_timestamp(info["out"], emp_settings)
                        - parse_timestamp(info["in"], emp_settings)
                    ).total_seconds()
                    // 60
                )
                worked_minutes = max(0, worked_minutes)
            except Exception:
                worked_minutes = 0
                data_quality_issues.append(f"{key}: could not parse punch times")
        elif info and info.get("in") and not info.get("out"):
            data_quality_issues.append(f"{key}: punch-in without punch-out")

        # Late (working days only, not week-off/holiday unless they punched)
        late_mins = 0
        if info and info.get("in") and not week_off and not holiday:
            late_info = evaluate_punch_in_late(info["in"], emp_settings, emp)
            late_mins = int(late_info.get("raw_late_minutes") or 0)
            if policy["type"] == "salon":
                # Count only >1h late toward half-day deduction days
                if late_info.get("salon_half_day"):
                    late_days += 1
                    late_events.append({
                        "date": key,
                        "late_minutes": late_mins,
                        "buffered": False,
                    })
                    calculation_steps.append(
                        f"{key}: Salon late {late_mins}m (>60m) = HALF-DAY LATE"
                    )
                elif late_mins > 0:
                    late_events.append({
                        "date": key,
                        "late_minutes": late_mins,
                        "buffered": True,
                    })
                    calculation_steps.append(
                        f"{key}: Salon late {late_mins}m (≤60m) = OK"
                    )
            elif late_mins > late_buffer:
                late_days += 1
                late_events.append({
                    "date": key,
                    "late_minutes": late_mins,
                    "buffered": False,
                })
                calculation_steps.append(
                    f"{key}: Late by {late_mins // 60}h {late_mins % 60}m "
                    f"(>{late_buffer} min buffer) = LATE DAY"
                )
            elif late_mins > 0:
                late_events.append({
                    "date": key,
                    "late_minutes": late_mins,
                    "buffered": True,
                })
                calculation_steps.append(
                    f"{key}: Late by {late_mins}m (≤{late_buffer} min buffer) = OK"
                )

        # Week off
        if week_off:
            week_off_days += 1
            if worked_minutes > 0:
                week_off_ot_minutes += worked_minutes
                current_ot_minutes += worked_minutes
                overtime_day_events.append({
                    "date": key,
                    "kind": "week_off",
                    "minutes": worked_minutes,
                })
                calculation_steps.append(
                    f"{key}: Week Off + worked {worked_minutes // 60}h {worked_minutes % 60}m → Week-Off OT"
                )
            else:
                calculation_steps.append(f"{key}: Week Off")
            continue

        # Paid holiday (HR-assigned) — no deduction; work goes to OT
        if holiday:
            holiday_days += 1
            holiday_events.append({
                "date": key,
                "name": holiday.get("name") or "Holiday",
                "paid": True,
            })
            if worked_minutes > 0:
                current_ot_minutes += worked_minutes
                overtime_day_events.append({
                    "date": key,
                    "kind": "holiday",
                    "minutes": worked_minutes,
                })
                calculation_steps.append(
                    f"{key}: Holiday ({holiday.get('name')}) + worked "
                    f"{worked_minutes // 60}h {worked_minutes % 60}m → OT"
                )
            else:
                calculation_steps.append(f"{key}: Holiday ({holiday.get('name')}) — paid")
            continue

        # Working day
        approval = approvals.get(key)
        if approval:
            leave_type = str(approval.get("type") or "full_day")
            if leave_type == "half_day":
                half_days += 1
                approved_leave_days += 0.5
                calculation_steps.append(
                    f"{key}: WhatsApp approved HALF-DAY"
                    + (f" ({approval.get('reason')})" if approval.get("reason") else "")
                    + " → 0.5 day"
                )
            else:
                absent_days += 1
                absent_dates.append(key)
                approved_leave_days += 1.0
                calculation_steps.append(
                    f"{key}: WhatsApp approved FULL-DAY OFF"
                    + (f" ({approval.get('reason')})" if approval.get("reason") else "")
                    + " → 1 day"
                )
            # Worked time on approved leave day still counts toward OT
            if worked_minutes > 0:
                current_ot_minutes += worked_minutes
                overtime_day_events.append({
                    "date": key,
                    "kind": "approved_leave_work",
                    "minutes": worked_minutes,
                })
            continue

        if worked_minutes >= MIN_PRESENT_MINUTES:
            # Present (≥4.5h). OT only beyond 9h (legacy Excel Present path).
            present_days += 1
            ot_mins = max(0, worked_minutes - FULL_DAY_OT_MINUTES)
            if ot_mins > 0:
                current_ot_minutes += ot_mins
                overtime_day_events.append({
                    "date": key,
                    "kind": "regular",
                    "minutes": ot_mins,
                    "hours_worked": round(worked_minutes / 60, 2),
                })
            calculation_steps.append(
                f"{key}: Present ({worked_minutes // 60}h {worked_minutes % 60}m)"
                + (f" + OT ({ot_mins // 60}h {ot_mins % 60}m)" if ot_mins else "")
            )
        elif worked_minutes > 0:
            absent_days += 1
            absent_dates.append(key)
            current_ot_minutes += worked_minutes
            overtime_day_events.append({
                "date": key,
                "kind": "short_day",
                "minutes": worked_minutes,
            })
            if wa_prod:
                extra = max(0.0, unapproved_cut - 1.0)
                unapproved_penalty_days += extra
                calculation_steps.append(
                    f"{key}: <4.5h + no WhatsApp approval → {unapproved_cut:g}-day pay cut "
                    f"(+ OT {worked_minutes // 60}h {worked_minutes % 60}m)"
                )
            else:
                data_quality_issues.append(
                    f"{key}: <4.5h worked ({worked_minutes // 60}h {worked_minutes % 60}m) → Absent + OT"
                )
                calculation_steps.append(
                    f"{key}: <4.5h worked → Absent + OT ({worked_minutes // 60}h {worked_minutes % 60}m)"
                )
        else:
            absent_days += 1
            absent_dates.append(key)
            if wa_prod:
                extra = max(0.0, unapproved_cut - 1.0)
                unapproved_penalty_days += extra
                calculation_steps.append(
                    f"{key}: Absent + no WhatsApp approval → {unapproved_cut:g}-day pay cut"
                )
            else:
                calculation_steps.append(f"{key}: Absent")

    # Previous OT carry-forward
    prev_ot_total = _prev_ot_minutes(emp)
    total_ot_minutes = prev_ot_total + current_ot_minutes
    overtime_day_units = total_ot_minutes // FULL_DAY_OT_MINUTES
    unused_ot_minutes = total_ot_minutes % FULL_DAY_OT_MINUTES

    # Late deduction days (first N free)
    if late_days > late_free:
        late_deduction_days = (late_days - late_free) * 0.5
        calculation_steps.append(
            f"Late deduction: ({late_days} late − {late_free} free) × 0.5 = {late_deduction_days} days"
        )
    else:
        late_deduction_days = 0.0
        calculation_steps.append(
            f"Late deduction: {late_days} late ≤ {late_free} free = 0"
        )

    base_deduction_days = (
        absent_days
        + late_deduction_days
        + (half_days * 0.5)
        + unapproved_penalty_days
    )
    # Note: approved half_days already counted via half_days*0.5; approved full days via absent_days
    # OT day-units offset base deductions (fractional OK)
    adjustment_ot_days = min(float(overtime_day_units), base_deduction_days)
    deduction_days = max(0.0, base_deduction_days - adjustment_ot_days)
    balance_ot_minutes = max(
        0, total_ot_minutes - int(round(adjustment_ot_days * FULL_DAY_OT_MINUTES))
    )

    daily_salary = (monthly_salary / days_in_month) if days_in_month and monthly_salary else 0.0
    deduction_amount = round(daily_salary * deduction_days, 2)
    manual_deductions = DeductionSheet.month_total(emp_id, year, month)
    final_salary = (
        round(monthly_salary - deduction_amount - manual_deductions, 2)
        if monthly_salary
        else None
    )
    if manual_deductions:
        calculation_steps.append(
            f"Manual deductions: ₹{manual_deductions:,.2f}"
        )

    prev_ot = _ot_parts(prev_ot_total)
    current_ot = _ot_parts(current_ot_minutes)
    total_ot = {**_ot_parts(total_ot_minutes), "days": overtime_day_units}
    week_off_ot = _ot_parts(week_off_ot_minutes)
    unused_ot = _ot_parts(unused_ot_minutes)
    adjustment_ot = {
        **_ot_parts(int(round(adjustment_ot_days * FULL_DAY_OT_MINUTES))),
        "days": round(adjustment_ot_days, 2),
    }
    balance_ot = _ot_parts(balance_ot_minutes)

    transparency = {
        "month_calculation": f"Days in {month_name} {year} = {days_in_month} days",
        "daily_salary_calculation": (
            f"Daily Salary = ₹{monthly_salary:,.0f} ÷ {days_in_month} = ₹{daily_salary:,.2f}"
        ),
        "base_deduction_calculation": (
            f"Base Deductions = Absent({absent_days}) + Late({late_deduction_days}) "
            f"+ Half({half_days}×0.5) + UnapprovedWA({unapproved_penalty_days}) "
            f"= {base_deduction_days} days"
        ),
        "ot_available_calculation": (
            f"Total OT = Previous({prev_ot['hours']}h {prev_ot['minutes']}m) + "
            f"Current({current_ot['hours']}h {current_ot['minutes']}m) = "
            f"{total_ot['hours']}h {total_ot['minutes']}m = {overtime_day_units} days"
        ),
        "adjustment_ot_calculation": (
            f"Adjustment OT = min({overtime_day_units} OT days, {base_deduction_days} deduction days) "
            f"= {adjustment_ot_days} days used"
        ),
        "final_deduction_calculation": (
            f"Final Deduction = {base_deduction_days} base − {adjustment_ot_days} OT used "
            f"= {deduction_days} days"
        ),
        "balance_ot_calculation": (
            f"Balance OT = {total_ot['hours']}h {total_ot['minutes']}m − "
            f"{adjustment_ot['hours']}h {adjustment_ot['minutes']}m = "
            f"{balance_ot['hours']}h {balance_ot['minutes']}m"
        ),
        "salary_deduction_calculation": (
            f"Salary Deduction = ₹{daily_salary:,.2f} × {deduction_days} = ₹{deduction_amount:,.2f}"
        ),
        "final_salary_calculation": (
            f"Final Salary = ₹{monthly_salary:,.0f} − ₹{deduction_amount:,.2f} = "
            f"₹{round(final_salary or 0):,.0f}"
        ),
    }

    calculation_steps.extend([
        "=== FINAL CALCULATIONS ===",
        f"Total OT: {total_ot['hours']}h {total_ot['minutes']}m = {overtime_day_units} days",
        f"Base deductions: {base_deduction_days} days",
        f"Adjustment OT used: {adjustment_ot_days} days",
        f"Final deduction: {deduction_days} days",
        f"Balance OT (carry forward): {balance_ot['hours']}h {balance_ot['minutes']}m",
    ])

    issue_rate = (len(data_quality_issues) / days_in_month) if days_in_month else 0
    if issue_rate == 0:
        quality = 100
    elif issue_rate <= 0.1:
        quality = 90
    elif issue_rate <= 0.2:
        quality = 80
    elif issue_rate <= 0.3:
        quality = 70
    elif issue_rate <= 0.4:
        quality = 60
    else:
        quality = 50

    attendance_summary = {
        "present_days": present_days,
        "absent_days": absent_days,
        "half_days": half_days,
        "late_days": late_days,
        "holiday_days": holiday_days,
        "week_off_days": week_off_days,
        "deduction_days": round(deduction_days, 2),
        "base_deduction_days": round(base_deduction_days, 2),
    }

    overtime_details = {
        "previous_month_ot": prev_ot,
        "current_month_ot": current_ot,
        "total_ot": total_ot,
        "used_week_off_ot": week_off_ot,
        "unused_ot": unused_ot,
        "adjustment_ot": adjustment_ot,
        "balance_ot": balance_ot,
    }

    return {
        "emp_id": emp_id,
        "emp_name": emp.get("name", ""),
        "designation": emp.get("designation", ""),
        "department": emp.get("department", ""),
        "branch": emp.get("branch", ""),
        "monthly_salary": monthly_salary,
        "has_salary": monthly_salary > 0,
        "year": year,
        "month": month,
        "month_name": month_name,
        "days_in_month": days_in_month,

        # v3 sections
        "attendance_summary": attendance_summary,
        "overtime_details": overtime_details,
        "transparency_details": transparency,
        "data_quality_issues": data_quality_issues,
        "data_quality_score": quality,
        "policy_applied": {
            "version": "3.0",
            "late_buffer": late_buffer,
            "late_policy": f"First {late_free} late days free, then 0.5 day each",
            "half_day_policy": "≥4.5h required to count as Present; work under 4.5h → Absent + minutes to OT",
            "ot_policy": "9 hours = 1 OT day; week-off / holiday work = OT; OT offsets absences",
            "leave_policy": "Paid holidays from HR; OT adjusts against absences; no separate paid leave in calc",
            "daily_rate_policy": "Daily salary = monthly ÷ calendar days in month",
        },

        # Compat / UI shortcuts
        "present_days": present_days,
        "absent_days": absent_days,
        "half_days": half_days,
        "holiday_days": holiday_days,
        "week_off_days": week_off_days,
        "late_days_count": late_days,
        "forgiven_late_days": min(late_days, late_free),
        "half_day_deductions": half_days,  # half-day attendance count
        "late_deduction_days": late_deduction_days,
        "overtime_hours": round(current_ot_minutes / 60, 2),
        "per_day_rate": round(daily_salary, 2),
        "daily_salary": round(daily_salary, 2),
        "absent_deduction": round(daily_salary * absent_days, 2),
        "late_deduction": round(daily_salary * late_deduction_days, 2),
        "overtime_pay": 0.0,  # v3 uses OT as day-offset, not cash add-on
        "manual_deductions": manual_deductions,
        "total_deductions": round(deduction_amount + manual_deductions, 2),
        "deduction_amount": round(deduction_amount + manual_deductions, 2),
        "deduction_days": round(deduction_days, 2),
        "gross_salary": monthly_salary,
        "net_salary": final_salary,
        "final_salary": final_salary,
        "prev_ot_hours": prev_ot["hours"],
        "prev_ot_minutes": prev_ot["minutes"],
        "balance_ot_hours": balance_ot["hours"],
        "balance_ot_minutes": balance_ot["minutes"],

        "highlights": {
            "holidays": holiday_events,
            "late_events": late_events,
            "absent_dates": absent_dates,
            "overtime_days": [
                {
                    "date": e["date"],
                    "overtime_hours": round(e["minutes"] / 60, 2),
                    "hours_worked": e.get("hours_worked"),
                    "kind": e.get("kind"),
                }
                for e in overtime_day_events
            ],
        },
        "calculation_steps": calculation_steps,
    }


def compute_monthly_payroll(
    year: int,
    month: int,
    *,
    branch: str = "",
    department: str = "",
    employees: Optional[list[dict]] = None,
) -> dict[str, Any]:
    from models.sheets import EmployeeSheet

    global_settings = SettingsSheet.get_all()
    payroll_settings = get_payroll_settings()
    month_holidays = HolidaySheet.all(month=f"{year}-{month:02d}")

    if employees is None:
        employees = EmployeeSheet.all(
            branch=branch or "",
            department=department or "",
        )

    rows = [
        compute_employee_payroll(
            emp, year, month, global_settings, payroll_settings, month_holidays
        )
        for emp in employees
    ]

    with_salary = [r for r in rows if r["has_salary"]]
    total_net = round(sum(r["net_salary"] or 0 for r in with_salary), 2)
    total_deductions = round(sum(r["total_deductions"] for r in with_salary), 2)

    return {
        "year": year,
        "month": month,
        "branch": branch or "All",
        "department": department or "All",
        "payroll_settings": payroll_settings,
        "summary": {
            "employee_count": len(rows),
            "with_salary_count": len(with_salary),
            "total_gross": round(sum(r["gross_salary"] for r in with_salary), 2),
            "total_deductions": total_deductions,
            "total_overtime_pay": 0.0,
            "total_net_pay": total_net,
        },
        "employees": rows,
    }
