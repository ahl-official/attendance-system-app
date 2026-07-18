from fastapi import APIRouter, HTTPException, Depends, Request, Header
from pydantic import BaseModel
from typing import Optional, List
import math
import os
from datetime import datetime
from models.sheets import AttendanceSheet, SettingsSheet, EmployeeSheet, BranchSheet, HolidaySheet
from utils.holiday_utils import holiday_on_date
from utils.datetime_utils import now_iso, parse_timestamp, local_date_from_timestamp, get_company_tz
from utils.shift_utils import shift_duration_hours, overtime_hours, regular_hours, is_week_off
from utils.branch_settings import effective_settings
from utils.late_policy import (
    evaluate_punch_in_late,
    build_monthly_late_summary,
    late_message_for_punch,
    get_late_policy,
)
from utils.auth import get_current_user, require_admin
from utils.client_ip import get_client_ip
from utils.wifi_lock import is_office_ip_allowed, wifi_lock_error
from utils.attendance_mode import get_attendance_mode
from utils.scanner_auth import verify_scanner_request
from utils.scanner_employee import resolve_scanner_employee
from utils.map_raw_attendance import map_pending_raw_to_attendance

router = APIRouter()

SCANNER_DEDUP_SECONDS = 60

def haversine(lat1, lon1, lat2, lon2):
    R = 6371000
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

def _employee_settings(emp: dict, global_settings: dict) -> dict:
    branch = BranchSheet.get_by_name(emp.get("branch", "")) if emp.get("branch") else None
    merged = effective_settings(global_settings, branch)
    merged["branch_name"] = emp.get("branch", "")
    merged["attendance_mode"] = get_attendance_mode(merged)
    return merged

def _late_payload_for_punch_in(emp_id: int, timestamp: str, settings: dict) -> dict:
    punch_dt = parse_timestamp(timestamp, settings)
    month_punches = AttendanceSheet.for_employee_month(emp_id, punch_dt.year, punch_dt.month)
    emp = EmployeeSheet.get_by_id(emp_id)
    late_info = evaluate_punch_in_late(timestamp, settings, emp)
    summary = build_monthly_late_summary(month_punches, settings, punch_dt.year, punch_dt.month, emp)
    day_detail = summary["days"].get(punch_dt.date().isoformat(), {})
    return {
        **late_info,
        "half_day_deduction": day_detail.get("half_day_deduction", False),
        "forgiven": day_detail.get("forgiven", False),
        "late_day_number": day_detail.get("late_day_number"),
        "message": late_message_for_punch(
            timestamp, settings, month_punches, punch_dt.year, punch_dt.month, emp
        ),
    }

def _validate_punch_sequence(emp_id: int, punch_type: str) -> None:
    today_punches = AttendanceSheet.for_employee_today(emp_id)
    ins = [p for p in today_punches if p["punch_type"] == "in"]
    outs = [p for p in today_punches if p["punch_type"] == "out"]
    if punch_type == "in" and len(ins) > len(outs):
        raise HTTPException(status_code=400, detail="Already punched in. Punch out first.")
    if punch_type == "out" and len(outs) >= len(ins):
        raise HTTPException(status_code=400, detail="No active punch-in found.")

def _auto_punch_type(emp_id: int) -> str:
    today_punches = AttendanceSheet.for_employee_today(emp_id)
    ins = [p for p in today_punches if p["punch_type"] == "in"]
    outs = [p for p in today_punches if p["punch_type"] == "out"]
    return "out" if len(ins) > len(outs) else "in"

def _is_duplicate_scanner_punch(emp_id: int, punch_type: str, timestamp: str, settings: dict) -> bool:
    punches = AttendanceSheet.for_employee_today(emp_id)
    if not punches:
        return False
    try:
        new_ts = parse_timestamp(timestamp, settings)
    except Exception:
        return False
    for p in reversed(punches):
        if p.get("punch_type") != punch_type:
            continue
        try:
            old_ts = parse_timestamp(p["timestamp"], settings)
        except Exception:
            continue
        if abs((new_ts - old_ts).total_seconds()) < SCANNER_DEDUP_SECONDS:
            return True
    return False

def _record_punch(
    emp: dict,
    punch_type: str,
    settings: dict,
    *,
    lat: float,
    lng: float,
    status: str,
    distance: float,
    timestamp: Optional[str] = None,
    skip_sequence_check: bool = False,
) -> tuple[dict, Optional[dict]]:
    ts = timestamp or now_iso(settings)
    if not skip_sequence_check:
        _validate_punch_sequence(emp["id"], punch_type)
    record = AttendanceSheet.add(
        emp_id=emp["id"],
        emp_name=emp["name"],
        punch_type=punch_type,
        timestamp=ts,
        lat=lat,
        lng=lng,
        status=status,
        distance=round(distance, 1),
    )
    late_payload = _late_payload_for_punch_in(emp["id"], ts, settings) if punch_type == "in" else None
    return record, late_payload

def _day_late_info(punch_in, settings: dict, year: int, month: int, month_punches: list) -> dict:
    if not punch_in:
        return {
            "is_late": False,
            "late_minutes": 0,
            "half_day_deduction": False,
            "forgiven": False,
            "late_day_number": None,
        }
    ts = punch_in["timestamp"] if isinstance(punch_in, dict) else punch_in
    summary = build_monthly_late_summary(month_punches, settings, year, month)
    day_key = parse_timestamp(ts, settings).date().isoformat()
    day_detail = summary["days"].get(day_key)
    if day_detail:
        return day_detail
    late_info = evaluate_punch_in_late(ts, settings)
    return {
        "is_late": late_info["is_late"],
        "late_minutes": late_info["late_minutes"],
        "half_day_deduction": False,
        "forgiven": False,
        "late_day_number": None,
    }

class PunchRequest(BaseModel):
    punch_type: str          # 'in' or 'out'
    lat: float
    lng: float
    accuracy: Optional[float] = None
    is_mock: Optional[bool] = False

class ScannerPunchRequest(BaseModel):
    api_key: str
    branch: str = "Salon"
    punch_type: str = "auto"   # auto | in | out
    emp_id: Optional[int] = None
    phone: Optional[str] = None
    scanner_user_id: Optional[str] = None
    timestamp: Optional[str] = None
    device_id: Optional[str] = None


@router.post("/punch")
def punch(req: PunchRequest, request: Request, current_user: dict = Depends(get_current_user)):
    if req.is_mock:
        raise HTTPException(status_code=400, detail="Mock/fake GPS detected. Punch rejected.")

    global_s = SettingsSheet.get_all()
    s = _employee_settings(current_user, global_s)

    if get_attendance_mode(s) == "scanner":
        raise HTTPException(
            status_code=400,
            detail="Salon attendance is recorded by the face scanner. Mobile GPS punch is not available.",
        )
    office_lat = float(s.get("office_lat", 19.06996))
    office_lng = float(s.get("office_lng", 72.83748))
    radius = int(s.get("radius_meters", 100))

    if s.get("wifi_lock_enabled") == "1":
        client_ip = get_client_ip(request)
        wifi_ip = s.get("wifi_ip") or ""
        if wifi_ip and not is_office_ip_allowed(client_ip, wifi_ip):
            raise HTTPException(status_code=400, detail=wifi_lock_error(client_ip, wifi_ip))

    distance = haversine(req.lat, req.lng, office_lat, office_lng)
    if distance > radius:
        raise HTTPException(
            status_code=400,
            detail=f"Outside office radius. You are {int(distance)}m away (allowed: {radius}m)."
        )

    if req.punch_type not in ("in", "out"):
        raise HTTPException(status_code=400, detail="punch_type must be in or out")

    record, late_payload = _record_punch(
        current_user,
        req.punch_type,
        s,
        lat=req.lat,
        lng=req.lng,
        status="approved",
        distance=round(distance, 1),
    )

    return {
        "success": True,
        "punch": record,
        "distance": round(distance, 1),
        "late": late_payload,
    }

@router.post("/scanner")
def scanner_punch(body: ScannerPunchRequest, request: Request):
    """
    Face scanner / LAN bridge endpoint.
    Writes attendance to Google Sheet (no GPS). Secured by SCANNER_API_KEY.
    """
    global_s = SettingsSheet.get_all()
    branch = BranchSheet.get_by_name(body.branch)
    if not branch:
        raise HTTPException(status_code=404, detail=f"Branch not found: {body.branch}")

    branch_settings = effective_settings(global_s, branch)
    branch_settings["branch_name"] = body.branch
    if get_attendance_mode(branch_settings) != "scanner":
        raise HTTPException(status_code=400, detail="This branch does not use face-scanner attendance")

    verify_scanner_request(request, body.api_key, branch_settings.get("wifi_ip") or "")

    emp = resolve_scanner_employee(
        emp_id=body.emp_id,
        phone=body.phone,
        scanner_user_id=body.scanner_user_id,
        branch=body.branch,
    )
    if str(emp.get("branch", "")).lower() != body.branch.lower():
        raise HTTPException(status_code=400, detail="Employee is not assigned to this branch")

    s = _employee_settings(emp, global_s)
    punch_type = body.punch_type.lower()
    if punch_type == "auto":
        punch_type = _auto_punch_type(emp["id"])
    elif punch_type not in ("in", "out"):
        raise HTTPException(status_code=400, detail="punch_type must be auto, in, or out")

    ts = body.timestamp or now_iso(s)
    if _is_duplicate_scanner_punch(emp["id"], punch_type, ts, s):
        return {"success": True, "duplicate": True, "message": "Ignored duplicate scanner event"}

    office_lat = float(s.get("office_lat", 19.06996))
    office_lng = float(s.get("office_lng", 72.83748))

    record, late_payload = _record_punch(
        emp,
        punch_type,
        s,
        lat=office_lat,
        lng=office_lng,
        status="scanner",
        distance=0,
        timestamp=ts,
    )

    return {
        "success": True,
        "punch": record,
        "employee": {"id": emp["id"], "name": emp["name"], "branch": emp.get("branch")},
        "late": late_payload,
        "source": "scanner",
        "device_id": body.device_id,
    }


def ingest_scanner_rows(rows: list[dict], *, branch: str = "Salon", source: str = "scanner") -> dict:
    """Bulk ingest parsed scanner / ATTLOG / CSV rows into Google Sheet."""
    global_s = SettingsSheet.get_all()
    branch_row = BranchSheet.get_by_name(branch)
    if not branch_row:
        raise HTTPException(status_code=404, detail=f"Branch not found: {branch}")

    branch_settings = effective_settings(global_s, branch_row)
    branch_settings["branch_name"] = branch
    if get_attendance_mode(branch_settings) != "scanner":
        raise HTTPException(status_code=400, detail=f"{branch} is not configured for scanner attendance")

    office_lat = float(branch_settings.get("office_lat", 19.06996))
    office_lng = float(branch_settings.get("office_lng", 72.83748))

    created = []
    skipped = []
    duplicates = 0

    for index, row in enumerate(rows, start=1):
        try:
            emp = resolve_scanner_employee(
                scanner_user_id=row.get("scanner_user_id"),
                name=row.get("name"),
                branch=branch,
            )
            if str(emp.get("branch", "")).lower() != branch.lower():
                skipped.append({"row": index, "reason": "Wrong branch", "pin": row.get("scanner_user_id")})
                continue

            s = _employee_settings(emp, global_s)
            punch_type = (row.get("punch_type") or "auto").lower()
            if punch_type == "auto":
                punch_type = _auto_punch_type(emp["id"])
            elif punch_type not in ("in", "out"):
                skipped.append({"row": index, "reason": "Invalid punch_type"})
                continue

            ts = row.get("timestamp") or now_iso(s)
            if _is_duplicate_scanner_punch(emp["id"], punch_type, ts, s):
                duplicates += 1
                continue

            record, _ = _record_punch(
                emp, punch_type, s,
                lat=office_lat, lng=office_lng,
                status="scanner", distance=0, timestamp=ts,
                skip_sequence_check=True,
            )
            created.append({
                "emp_id": emp["id"], "name": emp["name"],
                "punch_type": punch_type, "timestamp": ts,
                "id": record.get("id"), "source": source,
            })
        except HTTPException as exc:
            skipped.append({"row": index, "pin": row.get("scanner_user_id"), "name": row.get("name"), "reason": exc.detail})
        except Exception as exc:
            skipped.append({"row": index, "reason": str(exc)})

    synced_at = now_iso(branch_settings)
    SettingsSheet.set("last_scanner_sync", synced_at)
    return {
        "success": True,
        "synced_at": synced_at,
        "count": len(created),
        "created": created,
        "duplicates": duplicates,
        "skipped": skipped,
        "source": source,
    }


class ScannerCsvImport(BaseModel):
    api_key: str
    branch: str = "Salon"
    csv_text: str


@router.post("/scanner/csv")
def scanner_csv_import(body: ScannerCsvImport, request: Request):
    """Import logs exported from AiFace software (Log Info → Save logs as CSV)."""
    from utils.scanner_parse import parse_device_csv

    verify_scanner_request(request, body.api_key, "")
    rows = parse_device_csv(body.csv_text)
    if not rows:
        raise HTTPException(status_code=400, detail="No valid rows found in CSV")
    return ingest_scanner_rows(rows, branch=body.branch, source="csv")


class ScannerCsvAdminImport(BaseModel):
    branch: str = "Salon"
    csv_text: str


class ScannerBatchEvent(BaseModel):
    scanner_user_id: Optional[str] = None
    name: Optional[str] = None
    punch_type: str = "auto"
    timestamp: Optional[str] = None


class ScannerBatchRequest(BaseModel):
    api_key: str
    branch: str = "Salon"
    events: List[ScannerBatchEvent]


@router.post("/scanner/csv/admin")
def scanner_csv_admin_import(body: ScannerCsvAdminImport, current_user: dict = Depends(require_admin)):
    from utils.scanner_parse import parse_device_csv

    rows = parse_device_csv(body.csv_text)
    if not rows:
        raise HTTPException(status_code=400, detail="No valid rows found in CSV")
    return ingest_scanner_rows(rows, branch=body.branch, source="csv")


@router.post("/scanner/batch")
def scanner_batch_import(body: ScannerBatchRequest, request: Request):
    """Real-time bridge: send multiple punch events in one call."""
    verify_scanner_request(request, body.api_key, "")
    rows = [e.dict() for e in body.events]
    if not rows:
        raise HTTPException(status_code=400, detail="No events provided")
    return ingest_scanner_rows(rows, branch=body.branch, source="realtime")


@router.get("/today")
def today_status(current_user: dict = Depends(get_current_user)):
    global_s = SettingsSheet.get_all()
    s = _employee_settings(current_user, global_s)
    punches = AttendanceSheet.for_employee_today(current_user["id"])
    punches.sort(key=lambda p: p["timestamp"])
    ins = [p for p in punches if p["punch_type"] == "in"]
    outs = [p for p in punches if p["punch_type"] == "out"]
    punched_in = len(ins) > len(outs)
    # App rule: day punch-in = first in; day punch-out = last out.
    punch_in = ins[0] if ins else None
    punch_out = outs[-1] if outs and not punched_in else None

    late_today = None
    if punch_in:
        punch_dt = parse_timestamp(punch_in["timestamp"], s)
        month_punches = AttendanceSheet.for_employee_month(
            current_user["id"], punch_dt.year, punch_dt.month
        )
        late_info = evaluate_punch_in_late(punch_in["timestamp"], s, current_user)
        summary = build_monthly_late_summary(month_punches, s, punch_dt.year, punch_dt.month, current_user)
        day_detail = summary["days"].get(punch_dt.date().isoformat(), {})
        late_today = {
            **late_info,
            "half_day_deduction": day_detail.get("half_day_deduction", False),
            "forgiven": day_detail.get("forgiven", False),
            "late_day_number": day_detail.get("late_day_number"),
            "message": late_message_for_punch(
                punch_in["timestamp"], s, month_punches, punch_dt.year, punch_dt.month, current_user
            ),
        }

    policy = get_late_policy(s)
    return {
        "punched_in": punched_in,
        "punch_in": punch_in,
        "punch_out": punch_out,
        "all_punches": punches,
        "late": late_today,
        "late_policy": policy,
        "attendance_mode": get_attendance_mode(s),
    }

@router.get("/my/month")
def my_month(year: int, month: int, current_user: dict = Depends(get_current_user)):
    return AttendanceSheet.for_employee_month(current_user["id"], year, month)

@router.get("/my/late-summary")
def my_late_summary(year: int, month: int, current_user: dict = Depends(get_current_user)):
    global_s = SettingsSheet.get_all()
    s = _employee_settings(current_user, global_s)
    punches = AttendanceSheet.for_employee_month(current_user["id"], year, month)
    return build_monthly_late_summary(punches, s, year, month, current_user)

@router.get("/employee/{emp_id}/late-summary")
def employee_late_summary(
    emp_id: int,
    year: int,
    month: int,
    current_user: dict = Depends(require_admin),
):
    emp = EmployeeSheet.get_by_id(emp_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    global_s = SettingsSheet.get_all()
    s = _employee_settings(emp, global_s)
    punches = AttendanceSheet.for_employee_month(emp_id, year, month)
    return build_monthly_late_summary(punches, s, year, month, emp)

@router.post("/map-raw")
def map_raw_attendance(current_user: dict = Depends(require_admin)):
    """Admin: map pending Raw_Attendance rows into monthly attendance tabs."""
    try:
        return map_pending_raw_to_attendance(limit=2000)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/map-raw-internal")
def map_raw_attendance_internal(
    x_map_secret: Optional[str] = Header(default=None, alias="X-Map-Secret"),
):
    """
    Salon LAN bridge triggers this after writing Raw_Attendance.
    Mapping always runs on the VPS — never on the laptop.
    """
    expected = (os.environ.get("MAP_RAW_SECRET") or "").strip()
    if not expected or (x_map_secret or "").strip() != expected:
        raise HTTPException(status_code=401, detail="Invalid map secret")
    try:
        result = map_pending_raw_to_attendance(limit=2000, fresh_raw=True)
        if result.get("quota_blocked"):
            raise HTTPException(status_code=503, detail=result.get("error") or "Sheets quota exceeded")
        return result
    except HTTPException:
        raise
    except Exception as exc:
        msg = str(exc)
        if "429" in msg or "Quota" in msg:
            raise HTTPException(status_code=503, detail=msg) from exc
        raise HTTPException(status_code=500, detail=msg) from exc


@router.get("/date/{date_str}")
def attendance_by_date(
    date_str: str,
    department: Optional[str] = None,
    branch: Optional[str] = None,
    current_user: dict = Depends(require_admin),
):
    employees = EmployeeSheet.all(
        department=department or "",
        branch=branch or "",
    )
    global_settings = SettingsSheet.get_all()
    try:
        day = datetime.fromisoformat(date_str).date()
        year, month = day.year, day.month
    except ValueError:
        year, month = datetime.now().year, datetime.now().month

    # One cached read of attendance tab — filter in memory (was N sheet reads before).
    month_all = AttendanceSheet.for_month(year, month)
    day_punches = [
        p for p in month_all
        if local_date_from_timestamp(str(p.get("timestamp", "")), global_settings) == date_str
    ]
    month_by_emp: dict[str, list] = {}
    for p in month_all:
        month_by_emp.setdefault(str(p.get("emp_id")), []).append(p)

    month_holidays = HolidaySheet.all(month=f"{year}-{month:02d}")

    result = []
    for emp in employees:
        emp_id = str(emp["id"])
        settings = _employee_settings(emp, global_settings)
        emp_punches = [p for p in day_punches if str(p["emp_id"]) == emp_id]
        punch_in, punch_out = AttendanceSheet.day_first_in_last_out(emp_punches)
        month_punches = month_by_emp.get(emp_id, [])
        late_info = _day_late_info(punch_in, settings, year, month, month_punches)
        holiday = holiday_on_date(month_holidays, emp["id"], date_str)

        if punch_in and punch_out:
            h = (parse_timestamp(punch_out["timestamp"], settings) -
                 parse_timestamp(punch_in["timestamp"], settings)).total_seconds() / 3600
            status = "Present"
            hours_worked = round(h, 2)
            ot_hours = overtime_hours(hours_worked, settings)
        elif punch_in:
            status = "Not Punched Out"
            hours_worked = None
            ot_hours = None
        elif holiday:
            status = "Holiday"
            hours_worked = None
            ot_hours = None
        else:
            day_obj = datetime.fromisoformat(date_str).date() if date_str else None
            if day_obj and is_week_off(day_obj, settings):
                status = "Week Off"
            else:
                status = "Absent"
            hours_worked = None
            ot_hours = None

        result.append({
            **emp,
            "department_name": emp.get("department", ""),
            "branch_name": emp.get("branch", ""),
            "punch_in": punch_in["timestamp"] if punch_in else None,
            "punch_out": punch_out["timestamp"] if punch_out else None,
            "punch_in_id": punch_in.get("id") if punch_in else None,
            "punch_out_id": punch_out.get("id") if punch_out else None,
            "punch_source": (
                "admin" if (punch_in and punch_in.get("status") == "admin")
                    or (punch_out and punch_out.get("status") == "admin")
                else "scanner" if (punch_in and punch_in.get("status") == "scanner")
                    or (punch_out and punch_out.get("status") == "scanner")
                else "mobile"
            ),
            "hours_worked": hours_worked,
            "regular_hours": regular_hours(hours_worked, settings) if hours_worked is not None else None,
            "overtime_hours": ot_hours,
            "shift_hours": shift_duration_hours(settings),
            "status": status,
            "holiday_name": holiday.get("name") if holiday else None,
            "is_late": late_info.get("is_late", False),
            "late_minutes": late_info.get("late_minutes", 0),
            "half_day_deduction": late_info.get("half_day_deduction", False),
            "late_forgiven": late_info.get("forgiven", False),
            "late_day_number": late_info.get("late_day_number"),
        })
    return result


class AdminSetDayRequest(BaseModel):
    emp_id: int
    date: str  # YYYY-MM-DD
    punch_in: Optional[str] = None  # HH:MM — omit/null to leave unchanged
    punch_out: Optional[str] = None
    clear_in: bool = False
    clear_out: bool = False


def _parse_hm(value: str) -> tuple[int, int]:
    raw = (value or "").strip()
    if not raw:
        raise ValueError("Time is required")
    parts = raw.replace(".", ":").split(":")
    if len(parts) < 2:
        raise ValueError("Use HH:MM format")
    h, m = int(parts[0]), int(parts[1])
    if not (0 <= h <= 23 and 0 <= m <= 59):
        raise ValueError("Invalid time")
    return h, m


def _admin_day_timestamp(date_str: str, time_hm: str, settings: dict) -> str:
    h, m = _parse_hm(time_hm)
    y, mo, d = int(date_str[:4]), int(date_str[5:7]), int(date_str[8:10])
    tz = get_company_tz(settings)
    return datetime(y, mo, d, h, m, 0, tzinfo=tz).isoformat(timespec="seconds")


@router.post("/admin/set-day")
def admin_set_day(body: AdminSetDayRequest, current_user: dict = Depends(require_admin)):
    """Admin: set or clear punch-in / punch-out for an employee on a date."""
    if not body.clear_in and body.punch_in is None and not body.clear_out and body.punch_out is None:
        raise HTTPException(status_code=400, detail="Provide punch_in, punch_out, or a clear flag")

    emp = EmployeeSheet.get_by_id(body.emp_id)
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    try:
        datetime.fromisoformat(body.date)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid date") from exc

    settings = SettingsSheet.get_all()
    in_ts = out_ts = None
    try:
        if body.punch_in is not None and not body.clear_in:
            in_ts = _admin_day_timestamp(body.date, body.punch_in, settings)
        if body.punch_out is not None and not body.clear_out:
            out_ts = _admin_day_timestamp(body.date, body.punch_out, settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if in_ts and out_ts and parse_timestamp(out_ts, settings) <= parse_timestamp(in_ts, settings):
        raise HTTPException(status_code=400, detail="Punch out must be after punch in")

    deleted_in = deleted_out = 0
    punch_in_row = punch_out_row = None

    if body.clear_in or in_ts is not None:
        deleted_in = AttendanceSheet.delete_employee_day_punches(body.emp_id, body.date, ["in"])
    if body.clear_out or out_ts is not None:
        deleted_out = AttendanceSheet.delete_employee_day_punches(body.emp_id, body.date, ["out"])

    if in_ts is not None:
        punch_in_row = AttendanceSheet.add(
            body.emp_id, emp.get("name", ""), "in", in_ts, 0, 0, "admin", 0,
        )
    if out_ts is not None:
        punch_out_row = AttendanceSheet.add(
            body.emp_id, emp.get("name", ""), "out", out_ts, 0, 0, "admin", 0,
        )

    return {
        "ok": True,
        "emp_id": body.emp_id,
        "date": body.date,
        "deleted_in": deleted_in,
        "deleted_out": deleted_out,
        "punch_in": punch_in_row,
        "punch_out": punch_out_row,
        "cleared_in": body.clear_in,
        "cleared_out": body.clear_out,
        "edited_by": current_user.get("name") or current_user.get("phone") or "admin",
    }


@router.get("/employee/{emp_id}/month")
def employee_month(emp_id: int, year: int, month: int, current_user: dict = Depends(require_admin)):
    return AttendanceSheet.for_employee_month(emp_id, year, month)
