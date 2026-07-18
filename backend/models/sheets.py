"""
Google Sheets as the sole database.

Sheet layout (one Google Spreadsheet, multiple tabs):
  employees   | id | name | phone | role | department | branch | designation | monthly_salary | prev_ot_hours | prev_ot_minutes | created_at
  attendance  | id | emp_id | emp_name | punch_type | timestamp | lat | lng | status | distance_from_office
  settings    | key | value          (single row per key)
  branches    | id | name
  departments | id | name
  notes       | id | content | posted_by | date | created_at
  reports     | id | name | type | month | branch | department | generated_at | file_path

Setup:
  1. Create a Google Cloud service account and download credentials JSON.
  2. Share your Google Spreadsheet with the service account email (Editor).
  3. Set env vars:  GOOGLE_SHEETS_CREDS_JSON  (path to JSON file or JSON string)
                    GOOGLE_SPREADSHEET_ID      (the spreadsheet ID from the URL)
"""

import os
import json
import shutil
import base64
import threading
import re
import time
from pathlib import Path
from datetime import datetime, date
from typing import Optional, List, Dict, Any
from dotenv import load_dotenv
from utils.datetime_utils import now_iso, today_iso, parse_timestamp, local_date_from_timestamp
from utils.branch_settings import (
    DEFAULT_BACK_OFFICE_RULES,
    DEFAULT_SALON_RULES,
    rules_from_global,
    serialize_branch,
)

from models.apps_script_client import apps_script_enabled, call_action, call_action_health

_BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(_BACKEND_DIR / ".env")

DEFAULT_SPREADSHEET_ID = "1vRNv44R5SohaZVMiFGbGntevFS1rs9yhsiCtnHXb5hE"
DEFAULT_CREDS_FILE = _BACKEND_DIR / "service_account.json"

# ---------------------------------------------------------------------------
# Connection & sheet bootstrap
# ---------------------------------------------------------------------------

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]

SHEET_HEADERS = {
    "employees":   [
        "id", "name", "phone", "role", "department", "branch", "designation",
        "monthly_salary", "prev_ot_hours", "prev_ot_minutes", "created_at",
        "joining_date", "late_monthly_allowance",
    ],
    "attendance":  ["id", "emp_id", "emp_name", "punch_type", "timestamp", "lat", "lng", "status", "distance_from_office"],
    "settings":    ["key", "value"],
    "branches":    ["id", "name", "office_lat", "office_lng", "radius_meters",
                    "shift_start", "shift_end", "standard_shift_hours", "working_days",
                    "wifi_ip", "wifi_lock_enabled",
                    "late_policy_type", "late_grace_minutes", "late_monthly_allowance"],
    "departments": ["id", "name"],
    "notes":       ["id", "content", "posted_by", "date", "created_at"],
    "holidays":    ["id", "name", "month", "date", "scope", "emp_ids", "created_at", "created_by"],
    "leave_requests": ["id", "emp_id", "emp_name", "branch", "leave_type", "dates", "reason", "status", "created_at"],
    "deductions":  ["id", "emp_id", "emp_name", "amount", "reason", "date", "created_by", "created_at", "month"],
    "notifications": ["id", "emp_id", "emp_name", "kind", "title", "body", "due_date", "read", "created_at"],
    "wa_approvals": [
        "id", "emp_id", "emp_name", "date", "type", "type_raw", "department",
        "reason", "approved_by", "handover", "message_id", "chat_id", "raw_body",
        "match_status", "mode", "created_at", "month",
    ],
    "reports":     ["id", "name", "type", "month", "branch", "department", "generated_at", "file_path"],
    "Raw_Attendance": [
        "Record_ID", "Device_SN", "Employee_ID", "Employee_Name",
        "Punch_Timestamp", "Punch_Date", "Punch_Time", "Verify_Mode",
        "InOut", "Event", "Synced_At",
    ],
}

DEFAULT_SETTINGS = {
    "company_name":       "My Company",
    "address":            "",
    "gstin":              "",
    "office_lat":         "19.06996",
    "office_lng":         "72.83748",
    "radius_meters":      "100",
    "wifi_ip":            "",
    "wifi_lock_enabled":  "0",
    "shift_start":        "09:00",
    "shift_end":          "18:00",
    "standard_shift_hours": "9",
    "working_days":       '["Mon","Tue","Wed","Thu","Fri","Sat"]',
    "timezone":           "Asia/Kolkata",
    "payroll_ot_multiplier": "1.5",
    "payroll_late_half_day_fraction": "0.5",
    "payroll_late_buffer_minutes": "6",
    "payroll_late_free_allowance": "6",
}

DEFAULT_EMPLOYEES = [
    [1, "Admin User", "9999999999", "employee", "General", "Back Office", "Staff"],
    [2, "Amit", "9930068840", "admin", "General", "Back Office", "Administrator"],
    [3, "Aman", "7021247525", "admin", "General", "Back Office", "Administrator"],
    [4, "Salon Demo", "9222222222", "employee", "General", "Salon", "Stylist"],
]

_client_lock = threading.Lock()
_local_lock = threading.RLock()
_gc = None
_spreadsheet = None
_worksheet_cache: Dict[str, Any] = {}
_records_cache: Dict[str, tuple] = {}  # tab -> (expires_monotonic, records)
_RECORDS_TTL_SECONDS = 120.0
_BUNDLED_LOCAL_DB = _BACKEND_DIR / "local_data.json"


def _ensure_gspread():
    import gspread
    from google.oauth2.service_account import Credentials
    return gspread, Credentials


def _resolve_local_db_path() -> str:
    if os.environ.get("VERCEL"):
        return "/tmp/attendance_local_data.json"
    return str(_BUNDLED_LOCAL_DB)


LOCAL_DB_PATH = _resolve_local_db_path()


class WorksheetNotFound(Exception):
    pass


def _ensure_local_db_seeded():
    """Vercel's filesystem is read-only except /tmp — copy bundled seed data once."""
    if os.path.exists(LOCAL_DB_PATH):
        return
    if _BUNDLED_LOCAL_DB.exists():
        shutil.copy(_BUNDLED_LOCAL_DB, LOCAL_DB_PATH)


class LocalWorksheet:
    def __init__(self, title: str):
        self.title = title

    def _read_db(self) -> dict:
        _ensure_local_db_seeded()
        if not os.path.exists(LOCAL_DB_PATH):
            return {}
        with open(LOCAL_DB_PATH, "r", encoding="utf-8") as f:
            return json.load(f)

    def _write_db(self, db: dict):
        _ensure_local_db_seeded()
        with open(LOCAL_DB_PATH, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2)

    def _ensure_sheet(self, db: dict):
        db.setdefault(self.title, [SHEET_HEADERS[self.title]])

    def get_all_records(self) -> List[dict]:
        with _local_lock:
            db = self._read_db()
            self._ensure_sheet(db)
            self._write_db(db)
            rows = db[self.title]
            headers = rows[0]
            return [_row_to_dict(headers, row) for row in rows[1:]]

    def append_row(self, row: List[Any]):
        with _local_lock:
            db = self._read_db()
            self._ensure_sheet(db)
            db[self.title].append(row)
            self._write_db(db)

    def row_values(self, row_idx: int) -> List[Any]:
        with _local_lock:
            db = self._read_db()
            self._ensure_sheet(db)
            rows = db[self.title]
            if row_idx < 1 or row_idx > len(rows):
                return []
            return rows[row_idx - 1]

    def col_values(self, col_idx: int) -> List[Any]:
        with _local_lock:
            db = self._read_db()
            self._ensure_sheet(db)
            values = []
            for row in db[self.title]:
                values.append(row[col_idx - 1] if col_idx <= len(row) else "")
            return values

    def update(self, cell: str, values: List[List[Any]]):
        match = re.match(r"[A-Z]+(\d+)", cell)
        if not match:
            return
        row_idx = int(match.group(1))
        with _local_lock:
            db = self._read_db()
            self._ensure_sheet(db)
            rows = db[self.title]
            while len(rows) < row_idx:
                rows.append([])
            rows[row_idx - 1] = values[0]
            self._write_db(db)

    def update_cell(self, row_idx: int, col_idx: int, value: Any):
        with _local_lock:
            db = self._read_db()
            self._ensure_sheet(db)
            rows = db[self.title]
            while len(rows) < row_idx:
                rows.append([])
            row = rows[row_idx - 1]
            while len(row) < col_idx:
                row.append("")
            row[col_idx - 1] = value
            self._write_db(db)

    def delete_rows(self, row_idx: int):
        with _local_lock:
            db = self._read_db()
            self._ensure_sheet(db)
            rows = db[self.title]
            if 1 < row_idx <= len(rows):
                del rows[row_idx - 1]
            self._write_db(db)


class LocalSpreadsheet:
    def worksheets(self):
        db = self._read_db()
        return [LocalWorksheet(title) for title in db.keys()]

    def worksheet(self, tab_name: str):
        db = self._read_db()
        if tab_name not in db:
            raise WorksheetNotFound(tab_name)
        return LocalWorksheet(tab_name)

    def add_worksheet(self, title: str, rows: int = 1000, cols: int = 20):
        with _local_lock:
            db = self._read_db()
            db.setdefault(title, [])
            self._write_db(db)
        return LocalWorksheet(title)

    def _read_db(self) -> dict:
        _ensure_local_db_seeded()
        if not os.path.exists(LOCAL_DB_PATH):
            return {}
        with open(LOCAL_DB_PATH, "r", encoding="utf-8") as f:
            return json.load(f)

    def _write_db(self, db: dict):
        _ensure_local_db_seeded()
        with open(LOCAL_DB_PATH, "w", encoding="utf-8") as f:
            json.dump(db, f, indent=2)


def _decode_creds_b64(b64: str) -> str:
    cleaned = "".join(b64.split())
    if cleaned.startswith('"') and cleaned.endswith('"'):
        cleaned = cleaned[1:-1]
    if cleaned.startswith("'") and cleaned.endswith("'"):
        cleaned = cleaned[1:-1]
    padding = (-len(cleaned)) % 4
    if padding:
        cleaned += "=" * padding
    return base64.b64decode(cleaned).decode("utf-8")


def _resolve_creds_raw() -> str:
    if os.environ.get("VERCEL"):
        return ""
    b64 = os.environ.get("GOOGLE_SHEETS_CREDS_B64", "").strip()
    if b64:
        try:
            return _decode_creds_b64(b64)
        except Exception as exc:
            raise RuntimeError(
                "GOOGLE_SHEETS_CREDS_B64 is invalid. "
                "Delete GOOGLE_SHEETS_CREDS_JSON, re-paste the full Base64 line, and redeploy."
            ) from exc

    raw = os.environ.get("GOOGLE_SHEETS_CREDS_JSON", "").strip()
    if raw:
        if raw.startswith("{"):
            return raw
        path = Path(raw)
        if not path.is_absolute():
            path = _BACKEND_DIR / path
        if path.exists():
            return str(path)
        if os.path.exists(raw):
            return raw
    if DEFAULT_CREDS_FILE.exists():
        return str(DEFAULT_CREDS_FILE)
    return ""


def _resolve_spreadsheet_id() -> str:
    return os.environ.get("GOOGLE_SPREADSHEET_ID", DEFAULT_SPREADSHEET_ID).strip()


def _using_apps_script() -> bool:
    return apps_script_enabled()


def _as(action: str, args: Optional[dict] = None) -> Any:
    return call_action(action, args or {})


def _using_local_store() -> bool:
    if os.environ.get("VERCEL"):
        return False
    if _using_apps_script():
        return False
    return not _resolve_creds_raw() or not _resolve_spreadsheet_id()


def _load_creds_info() -> dict:
    raw = _resolve_creds_raw()
    if not raw:
        raise RuntimeError(
            "Google Sheets credentials not found. "
            "Place service_account.json in the backend/ folder "
            "or set GOOGLE_SHEETS_CREDS_JSON."
        )
    if not raw.strip().startswith("{"):
        with open(raw, encoding="utf-8") as f:
            return json.load(f)

    text = raw.strip()
    if (text.startswith("'") and text.endswith("'")) or (text.startswith('"') and text.endswith('"')):
        text = text[1:-1].strip()

    attempts = [
        text,
        text.replace("\r\n", "\n"),
        "".join(line.strip() for line in text.splitlines()),
    ]
    last_error = None
    for candidate in attempts:
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc
    raise RuntimeError(
        "GOOGLE_SHEETS_CREDS_JSON is invalid JSON. "
        "Delete it on Vercel and use GOOGLE_SHEETS_CREDS_B64 instead."
    ) from last_error


def _get_credentials():
    gspread, Credentials = _ensure_gspread()
    info = _load_creds_info()
    return Credentials.from_service_account_info(info, scopes=SCOPES)


def _service_account_email() -> Optional[str]:
    try:
        return _load_creds_info().get("client_email")
    except Exception:
        return None


def get_spreadsheet():
    global _gc, _spreadsheet
    with _client_lock:
        if _spreadsheet is not None:
            return _spreadsheet
        if _using_local_store():
            _spreadsheet = LocalSpreadsheet()
            return _spreadsheet
        try:
            gspread, _Credentials = _ensure_gspread()
            creds = _get_credentials()
            _gc = gspread.authorize(creds)
            spreadsheet_id = _resolve_spreadsheet_id()
            if not spreadsheet_id:
                raise RuntimeError("GOOGLE_SPREADSHEET_ID not set.")
            _spreadsheet = _gc.open_by_key(spreadsheet_id)
            return _spreadsheet
        except Exception as exc:
            email = _service_account_email() or "your service account email"
            sheet_id = _resolve_spreadsheet_id()
            raise RuntimeError(
                f"Cannot open Google Sheet {sheet_id}. "
                f"Open the sheet → Share → add {email} with Editor access. "
                f"Details: {exc}"
            ) from exc


def _invalidate_sheet_cache(tab_name: Optional[str] = None) -> None:
    """Drop cached worksheet handles / row caches after writes or on reconnect."""
    with _client_lock:
        if tab_name is None:
            _worksheet_cache.clear()
            _records_cache.clear()
        else:
            _worksheet_cache.pop(tab_name, None)
            _records_cache.pop(tab_name, None)


def _headers_for_tab(tab_name: str) -> List[str]:
    if tab_name in SHEET_HEADERS:
        return list(SHEET_HEADERS[tab_name])
    if re.match(r"^attendance_\d{4}-\d{2}$", tab_name):
        return list(SHEET_HEADERS["attendance"])
    raise KeyError(f"No headers defined for tab {tab_name}")


def attendance_month_tab(year: int, month: int) -> str:
    return f"attendance_{int(year):04d}-{int(month):02d}"


def _year_month_from_timestamp(timestamp: str, settings: Optional[dict] = None) -> tuple[int, int]:
    settings = settings or {}
    try:
        dt = parse_timestamp(timestamp, settings)
        return dt.year, dt.month
    except Exception:
        now = datetime.now()
        return now.year, now.month


def get_sheet(tab_name: str):
    with _client_lock:
        cached = _worksheet_cache.get(tab_name)
        if cached is not None:
            return cached

    headers = _headers_for_tab(tab_name)
    ss = get_spreadsheet()
    if _using_local_store():
        try:
            ws = ss.worksheet(tab_name)
        except WorksheetNotFound:
            ws = ss.add_worksheet(title=tab_name, rows=2000, cols=len(headers) + 2)
            ws.append_row(headers)
        with _client_lock:
            _worksheet_cache[tab_name] = ws
        return ws
    gspread, _ = _ensure_gspread()
    try:
        ws = ss.worksheet(tab_name)
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(title=tab_name, rows=2000, cols=len(headers) + 2)
        ws.append_row(headers)
    # Ensure header row exists on empty sheets
    try:
        if not ws.row_values(1):
            ws.append_row(headers)
    except Exception:
        pass
    with _client_lock:
        _worksheet_cache[tab_name] = ws
    return ws


def _get_cached_records(tab_name: str) -> List[dict]:
    """Read tab rows with a short TTL to stay under Sheets API per-minute quotas."""
    now = time.monotonic()
    with _client_lock:
        hit = _records_cache.get(tab_name)
        if hit and hit[0] > now:
            return [dict(r) for r in hit[1]]

    ws = get_sheet(tab_name)
    records = [dict(r) for r in ws.get_all_records()]
    with _client_lock:
        _records_cache[tab_name] = (now + _RECORDS_TTL_SECONDS, records)
    return [dict(r) for r in records]


def _tab_exists(tab_name: str) -> bool:
    with _client_lock:
        if tab_name in _worksheet_cache:
            return True
    try:
        ss = get_spreadsheet()
        if _using_local_store():
            ss.worksheet(tab_name)
            return True
        gspread, _ = _ensure_gspread()
        try:
            ss.worksheet(tab_name)
            return True
        except gspread.WorksheetNotFound:
            return False
    except Exception:
        return False


def _get_cached_records_if_exists(tab_name: str) -> List[dict]:
    if not _tab_exists(tab_name):
        return []
    return _get_cached_records(tab_name)

def get_datastore_info() -> dict:
    # Cache metadata briefly — listing worksheets is a Sheets API read.
    now = time.monotonic()
    with _client_lock:
        meta = _records_cache.get("__datastore_info__")
        if meta and meta[0] > now:
            return dict(meta[1])

    info = _get_datastore_info_uncached()
    with _client_lock:
        _records_cache["__datastore_info__"] = (now + _RECORDS_TTL_SECONDS, dict(info))
    return info


def _get_datastore_info_uncached() -> dict:
    if _using_apps_script():
        info = {
            "type": "apps_script",
            "spreadsheet_id": _resolve_spreadsheet_id(),
            "creds_configured": False,
            "creds_format": None,
            "service_account_email": None,
        }
        try:
            health = call_action_health()
            info["spreadsheet_id"] = health.get("spreadsheet_id") or info["spreadsheet_id"]
            info["spreadsheet_title"] = health.get("spreadsheet_title")
            info["tabs"] = health.get("tabs", [])
            info["timezone"] = health.get("timezone")
        except Exception as exc:
            info["connection_error"] = str(exc)[:500]
            info["type"] = "disconnected"
        return info

    using_local = _using_local_store()
    info = {
        "type": "local_json" if using_local else "google_sheets",
        "spreadsheet_id": None if using_local else _resolve_spreadsheet_id(),
        "creds_configured": bool(
            os.environ.get("GOOGLE_SHEETS_CREDS_JSON", "").strip()
            or os.environ.get("GOOGLE_SHEETS_CREDS_B64", "").strip()
            or DEFAULT_CREDS_FILE.exists()
        ),
        "creds_format": (
            "base64" if os.environ.get("GOOGLE_SHEETS_CREDS_B64", "").strip()
            else "json" if os.environ.get("GOOGLE_SHEETS_CREDS_JSON", "").strip()
            else "file" if DEFAULT_CREDS_FILE.exists()
            else None
        ),
        "service_account_email": None,
    }
    if os.environ.get("GOOGLE_SHEETS_CREDS_B64", "").strip() and not _resolve_creds_raw():
        info["connection_error"] = (
            "GOOGLE_SHEETS_CREDS_B64 is invalid. "
            "Re-paste the full single line with no quotes or line breaks."
        )
        info["type"] = "disconnected"
        return info
    try:
        info["service_account_email"] = _service_account_email()
    except Exception:
        pass
    if using_local:
        return info
    try:
        ss = get_spreadsheet()
        info["spreadsheet_title"] = ss.title
        info["tabs"] = [ws.title for ws in ss.worksheets()]
        if isinstance(ss, LocalSpreadsheet):
            info["type"] = "local_json"
            info["warning"] = "Credentials are set but Google Sheets is not connected."
    except Exception as exc:
        info["connection_error"] = str(exc)
        info["type"] = "disconnected"
    return info

def init_sheets():
    """Called at startup — ensures all tabs + default data exist."""
    if os.environ.get("VERCEL") and not _using_apps_script():
        print(
            "Vercel requires Apps Script. Set APPS_SCRIPT_URL and APPS_SCRIPT_SECRET, "
            "and remove GOOGLE_SHEETS_CREDS_B64."
        )
        return

    if _using_apps_script():
        try:
            call_action_health()
            print("Attendance data connected via Apps Script (SpreadsheetApp).")
        except Exception as exc:
            print(f"Apps Script health check failed: {exc}")
        return

    if _using_local_store():
        _ensure_local_db_seeded()
    ss = get_spreadsheet()
    existing = {ws.title for ws in ss.worksheets()}

    for tab, headers in SHEET_HEADERS.items():
        if tab == "attendance":
            continue  # monthly tabs: attendance_YYYY-MM
        if tab not in existing:
            ws = ss.add_worksheet(title=tab, rows=1000, cols=len(headers) + 2)
            ws.append_row(headers)

    # Ensure current month attendance tab exists
    try:
        now = datetime.now()
        month_tab = attendance_month_tab(now.year, now.month)
        get_sheet(month_tab)
    except Exception as exc:
        print(f"Could not ensure monthly attendance tab: {exc}")

    if _using_local_store():
        with _local_lock:
            local_ss = LocalSpreadsheet()
            db = local_ss._read_db()
            for tab, headers in SHEET_HEADERS.items():
                if tab == "attendance":
                    continue
                rows = db.setdefault(tab, [headers])
                if not rows:
                    rows.append(headers)
                if rows[0] != headers:
                    rows.insert(0, headers)
                db[tab] = [rows[0]] + [row for row in rows[1:] if row != headers]
            # current month attendance tab
            now = datetime.now()
            month_tab = attendance_month_tab(now.year, now.month)
            month_headers = SHEET_HEADERS["attendance"]
            rows = db.setdefault(month_tab, [month_headers])
            if not rows:
                rows.append(month_headers)
            if rows[0] != month_headers:
                rows.insert(0, month_headers)
            db[month_tab] = [rows[0]] + [row for row in rows[1:] if row != month_headers]
            local_ss._write_db(db)

    # Seed default settings
    ws = get_sheet("settings")
    rows = ws.get_all_records()
    existing_keys = {r["key"] for r in rows}
    for k, v in DEFAULT_SETTINGS.items():
        if k not in existing_keys:
            ws.append_row([k, v])

    # Seed default branches with per-branch rules
    _ensure_default_branches()
    _migrate_branch_late_policies()
    _migrate_head_office_employees()
    _migrate_employee_salary_column()
    _migrate_employee_lifecycle_columns()

    # Seed default department
    if not get_sheet("departments").get_all_records():
        get_sheet("departments").append_row([1, "General"])

    # Seed default demo employees
    emp_ws = get_sheet("employees")
    employees = emp_ws.get_all_records()
    existing_phones = {str(e.get("phone", "")).strip() for e in employees}
    existing_ids = [
        int(e.get("id", 0))
        for e in employees
        if str(e.get("id", "")).isdigit()
    ]
    next_id = max(existing_ids, default=0) + 1
    for default_id, name, phone, role, department, branch, designation in DEFAULT_EMPLOYEES:
        if phone in existing_phones:
            continue
        emp_id = default_id if default_id not in existing_ids else next_id
        next_id = max(next_id, emp_id + 1)
        emp_ws.append_row([emp_id, name, phone, role, department, branch, designation, "", "0", "0", now_iso()])
        existing_phones.add(phone)
        existing_ids.append(emp_id)

    store = "local JSON store" if _using_local_store() else "Google Sheets"
    if _using_local_store() and _resolve_spreadsheet_id():
        print(
            f"Attendance data initialized using {store}. "
            f"Add backend/service_account.json and share the Google Sheet to switch to Google Sheets."
        )
    else:
        print(f"Attendance data initialized successfully using {store}.")


# ---------------------------------------------------------------------------
# Generic CRUD helpers
# ---------------------------------------------------------------------------

def _next_id(ws) -> int:
    """Return max(id) + 1 across all rows, or 1 if empty."""
    records = ws.get_all_records()
    if not records:
        return 1
    ids = [int(r.get("id", 0)) for r in records if str(r.get("id", "")).isdigit()]
    return max(ids, default=0) + 1


def _find_row_index(ws, col_name: str, value: Any) -> Optional[int]:
    """Return 1-based row index (including header) or None."""
    headers = ws.row_values(1)
    if col_name not in headers:
        return None
    col_idx = headers.index(col_name) + 1
    col_values = ws.col_values(col_idx)
    for i, v in enumerate(col_values):
        if i == 0:
            continue  # skip header
        if str(v) == str(value):
            return i + 1  # 1-based
    return None


def _row_to_dict(headers: List[str], row: List[str]) -> Dict[str, str]:
    d = {}
    for i, h in enumerate(headers):
        d[h] = row[i] if i < len(row) else ""
    return d


# ---------------------------------------------------------------------------
# Employees
# ---------------------------------------------------------------------------

class EmployeeSheet:
    @staticmethod
    def all(search: str = "", department: str = "", branch: str = "") -> List[dict]:
        if _using_apps_script():
            return _as("employees.all", {"search": search, "department": department, "branch": branch})
        records = _get_cached_records("employees")
        result = []
        for r in records:
            if search and search.lower() not in r["name"].lower() and search not in r["phone"]:
                continue
            if department and r.get("department", "").lower() != department.lower():
                continue
            if branch and r.get("branch", "").lower() != branch.lower():
                continue
            result.append(dict(r))
        return sorted(result, key=lambda x: x.get("name", ""))

    @staticmethod
    def get_by_id(emp_id: int) -> Optional[dict]:
        if _using_apps_script():
            return _as("employees.get_by_id", {"emp_id": emp_id})
        for r in _get_cached_records("employees"):
            if str(r.get("id")) == str(emp_id):
                return dict(r)
        return None

    @staticmethod
    def get_by_phone(phone: str) -> Optional[dict]:
        if _using_apps_script():
            return _as("employees.get_by_phone", {"phone": phone})
        for r in _get_cached_records("employees"):
            if str(r.get("phone", "")).strip() == str(phone).strip():
                return dict(r)
        return None

    @staticmethod
    def create(name: str, phone: str, role: str, department: str, branch: str, designation: str) -> dict:
        if _using_apps_script():
            return _as("employees.create", {
                "name": name, "phone": phone, "role": role,
                "department": department, "branch": branch, "designation": designation,
            })
        ws = get_sheet("employees")
        if EmployeeSheet.get_by_phone(phone):
            raise ValueError("Phone number already registered")
        new_id = _next_id(ws)
        row = [new_id, name, phone, role, department or "", branch or "", designation or "", "", "0", "0", now_iso()]
        ws.append_row(row)
        _invalidate_sheet_cache("employees")
        return {"id": new_id, "name": name, "phone": phone, "role": role,
                "department": department, "branch": branch, "designation": designation}

    @staticmethod
    def bulk_create(employees: List[dict], default_branch: str = "") -> dict:
        if _using_apps_script():
            return _as("employees.bulk_create", {
                "employees": employees,
                "default_branch": default_branch,
            })
        created = []
        skipped = []
        for index, item in enumerate(employees, start=1):
            phone = str(item.get("phone", "")).strip()
            name = str(item.get("name", "")).strip()
            if not name or not phone:
                skipped.append({"row": index, "phone": phone, "reason": "Name and phone required"})
                continue
            if EmployeeSheet.get_by_phone(phone):
                skipped.append({"row": index, "phone": phone, "reason": "Phone already registered"})
                continue
            try:
                row = EmployeeSheet.create(
                    name=name,
                    phone=phone,
                    role=item.get("role") or "employee",
                    department=item.get("department") or "General",
                    branch=item.get("branch") or default_branch or "Back Office",
                    designation=item.get("designation") or "Employee",
                )
                created.append(row)
            except ValueError as exc:
                skipped.append({"row": index, "phone": phone, "reason": str(exc)})
        return {"created": created, "skipped": skipped, "count": len(created)}

    @staticmethod
    def update(emp_id: int, fields: dict) -> Optional[dict]:
        if _using_apps_script():
            return _as("employees.update", {"emp_id": emp_id, "fields": fields})
        ws = get_sheet("employees")
        headers = ws.row_values(1)
        row_idx = _find_row_index(ws, "id", emp_id)
        if not row_idx:
            return None
        row = ws.row_values(row_idx)
        rec = _row_to_dict(headers, row)
        rec.update(fields)
        ws.update(f"A{row_idx}", [[rec.get(h, "") for h in headers]])
        _invalidate_sheet_cache("employees")
        return rec

    @staticmethod
    def delete(emp_id: int) -> bool:
        if _using_apps_script():
            return bool(_as("employees.delete", {"emp_id": emp_id}))
        ws = get_sheet("employees")
        row_idx = _find_row_index(ws, "id", emp_id)
        if not row_idx:
            return False
        ws.delete_rows(row_idx)
        _invalidate_sheet_cache("employees")
        return True


# ---------------------------------------------------------------------------
# Attendance (monthly tabs: attendance_YYYY-MM)
# ---------------------------------------------------------------------------

class AttendanceSheet:
    @staticmethod
    def month_tab(year: int, month: int) -> str:
        return attendance_month_tab(year, month)

    @staticmethod
    def _records_for_month(year: int, month: int) -> List[dict]:
        """Load punches for one month from monthly tab (+ legacy attendance tab if present)."""
        if _using_apps_script():
            return [dict(r) for r in _as("attendance.for_month", {"year": year, "month": month})]

        settings = SettingsSheet.get_all()
        tab = attendance_month_tab(year, month)
        rows = [dict(r) for r in _get_cached_records(tab)]

        # Legacy flat "attendance" tab — include only rows for this month
        legacy = _get_cached_records_if_exists("attendance")
        for r in legacy:
            ts = str(r.get("timestamp", ""))
            if not ts:
                continue
            try:
                local_dt = parse_timestamp(ts, settings)
                if local_dt.year == year and local_dt.month == month:
                    rows.append(dict(r))
            except ValueError:
                continue
        return rows

    @staticmethod
    def add(emp_id: int, emp_name: str, punch_type: str, timestamp: str,
            lat: float, lng: float, status: str, distance: float) -> dict:
        if _using_apps_script():
            row = _as("attendance.add", {
                "emp_id": emp_id, "emp_name": emp_name, "punch_type": punch_type,
                "timestamp": timestamp, "lat": lat, "lng": lng,
                "status": status, "distance": distance,
            })
            return {
                **row,
                "distance_from_office": row.get("distance_from_office", row.get("distance", distance)),
            }
        settings = SettingsSheet.get_all()
        year, month = _year_month_from_timestamp(timestamp, settings)
        tab = attendance_month_tab(year, month)
        ws = get_sheet(tab)
        new_id = _next_id(ws)
        row = [new_id, emp_id, emp_name, punch_type, timestamp,
               round(lat, 6), round(lng, 6), status, round(distance, 1)]
        ws.append_row(row)
        _invalidate_sheet_cache(tab)
        return {
            "id": new_id, "emp_id": emp_id, "emp_name": emp_name,
            "punch_type": punch_type, "timestamp": timestamp,
            "lat": lat, "lng": lng, "status": status, "distance_from_office": distance
        }

    @staticmethod
    def all_records() -> List[dict]:
        """Current calendar month only (monthly storage model)."""
        settings = SettingsSheet.get_all()
        try:
            now = parse_timestamp(now_iso(settings), settings)
        except Exception:
            now = datetime.now()
        return AttendanceSheet._records_for_month(now.year, now.month)

    @staticmethod
    def for_employee_today(emp_id: int) -> List[dict]:
        settings = SettingsSheet.get_all()
        today = today_iso(settings)
        if _using_apps_script():
            rows = _as("attendance.for_employee_today", {"emp_id": emp_id, "today": today})
            return [
                dict(r) for r in rows
                if local_date_from_timestamp(str(r.get("timestamp", "")), settings) == today
            ]
        try:
            y, m = int(today[:4]), int(today[5:7])
        except Exception:
            now = datetime.now()
            y, m = now.year, now.month
        return [
            dict(r) for r in AttendanceSheet._records_for_month(y, m)
            if str(r.get("emp_id")) == str(emp_id)
            and local_date_from_timestamp(str(r.get("timestamp", "")), settings) == today
        ]

    @staticmethod
    def for_employee_month(emp_id: int, year: int, month: int) -> List[dict]:
        if _using_apps_script():
            settings = SettingsSheet.get_all()
            rows = _as("attendance.for_employee_month", {"emp_id": emp_id, "year": year, "month": month})
            result = []
            for r in rows:
                ts = str(r.get("timestamp", ""))
                if not ts:
                    continue
                try:
                    local_dt = parse_timestamp(ts, settings)
                    if local_dt.year == year and local_dt.month == month:
                        result.append(dict(r))
                except ValueError:
                    continue
            return result
        return [
            dict(r) for r in AttendanceSheet._records_for_month(year, month)
            if str(r.get("emp_id")) == str(emp_id)
        ]

    @staticmethod
    def for_month(year: int, month: int) -> List[dict]:
        return [dict(r) for r in AttendanceSheet._records_for_month(year, month)]

    @staticmethod
    def for_date(date_str: str) -> List[dict]:
        settings = SettingsSheet.get_all()
        if _using_apps_script():
            rows = _as("attendance.for_date", {"date_str": date_str})
            return [
                dict(r) for r in rows
                if local_date_from_timestamp(str(r.get("timestamp", "")), settings) == date_str
            ]
        try:
            y, m = int(date_str[:4]), int(date_str[5:7])
        except Exception:
            now = datetime.now()
            y, m = now.year, now.month
        return [
            dict(r) for r in AttendanceSheet._records_for_month(y, m)
            if local_date_from_timestamp(str(r.get("timestamp", "")), settings) == date_str
        ]

    @staticmethod
    def for_employee_date(emp_id: int, date_str: str) -> List[dict]:
        return [
            dict(r) for r in AttendanceSheet.for_date(date_str)
            if str(r.get("emp_id")) == str(emp_id)
        ]

    @staticmethod
    def day_first_in_last_out(punches: List[dict]) -> tuple[Optional[dict], Optional[dict]]:
        """App display/payroll day view: first punch-in + last punch-out only.

        Intermediate scanner punches are kept in storage but must not replace
        the day's shown in/out times.
        """
        ordered = sorted(punches, key=lambda p: str(p.get("timestamp") or ""))
        ins = [p for p in ordered if str(p.get("punch_type") or "").lower() == "in"]
        outs = [p for p in ordered if str(p.get("punch_type") or "").lower() == "out"]
        return (ins[0] if ins else None, outs[-1] if outs else None)

    @staticmethod
    def get_by_id(punch_id: int, year: int, month: int) -> Optional[dict]:
        for r in AttendanceSheet._records_for_month(year, month):
            if str(r.get("id")) == str(punch_id):
                return dict(r)
        return None

    @staticmethod
    def update(punch_id: int, year: int, month: int, fields: dict) -> Optional[dict]:
        """Update a punch row in attendance_YYYY-MM."""
        if _using_apps_script():
            row = _as("attendance.update", {
                "punch_id": punch_id,
                "year": year,
                "month": month,
                "fields": fields,
            })
            return dict(row) if row else None
        tab = attendance_month_tab(year, month)
        ws = get_sheet(tab)
        headers = ws.row_values(1)
        row_idx = _find_row_index(ws, "id", punch_id)
        if not row_idx:
            return None
        row = ws.row_values(row_idx)
        rec = _row_to_dict(headers, row)
        allowed = {"punch_type", "timestamp", "status", "lat", "lng", "distance_from_office", "emp_name"}
        for k, v in fields.items():
            if k in allowed and k in headers:
                rec[k] = v
        ws.update(f"A{row_idx}", [[rec.get(h, "") for h in headers]])
        _invalidate_sheet_cache(tab)
        return rec

    @staticmethod
    def delete(punch_id: int, year: int, month: int) -> bool:
        if _using_apps_script():
            return bool(_as("attendance.delete", {
                "punch_id": punch_id, "year": year, "month": month,
            }))
        tab = attendance_month_tab(year, month)
        ws = get_sheet(tab)
        row_idx = _find_row_index(ws, "id", punch_id)
        if not row_idx:
            return False
        ws.delete_rows(row_idx)
        _invalidate_sheet_cache(tab)
        return True

    @staticmethod
    def delete_employee_day_punches(emp_id: int, date_str: str, punch_types: Optional[List[str]] = None) -> int:
        """Delete punches for emp on date. Optionally filter by punch_type list."""
        try:
            y, m = int(date_str[:4]), int(date_str[5:7])
        except Exception:
            return 0
        day_rows = [
            r for r in AttendanceSheet.for_employee_date(emp_id, date_str)
            if not punch_types or str(r.get("punch_type") or "").lower() in punch_types
        ]
        if not day_rows:
            return 0
        if _using_apps_script():
            deleted = 0
            for r in day_rows:
                try:
                    pid = int(r["id"])
                except (TypeError, ValueError):
                    continue
                if AttendanceSheet.delete(pid, y, m):
                    deleted += 1
            return deleted
        tab = attendance_month_tab(y, m)
        ws = get_sheet(tab)
        row_indices = []
        for r in day_rows:
            idx = _find_row_index(ws, "id", r.get("id"))
            if idx:
                row_indices.append(idx)
        deleted = 0
        for idx in sorted(set(row_indices), reverse=True):
            ws.delete_rows(idx)
            deleted += 1
        if deleted:
            _invalidate_sheet_cache(tab)
        return deleted


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

class SettingsSheet:
    @staticmethod
    def get_all() -> dict:
        if _using_apps_script():
            return _as("settings.get_all")
        records = _get_cached_records("settings")
        result = {}
        for r in records:
            result[r["key"]] = r["value"]
        return result

    @staticmethod
    def get(key: str, default: str = "") -> str:
        return SettingsSheet.get_all().get(key, default)

    @staticmethod
    def set(key: str, value: str):
        if _using_apps_script():
            _as("settings.set", {"key": key, "value": value})
            return
        ws = get_sheet("settings")
        row_idx = _find_row_index(ws, "key", key)
        if row_idx:
            ws.update_cell(row_idx, 2, value)
        else:
            ws.append_row([key, value])
        _invalidate_sheet_cache("settings")

    @staticmethod
    def update_many(updates: dict):
        """Batch update multiple settings keys."""
        if _using_apps_script():
            _as("settings.update_many", {"updates": {k: str(v) for k, v in updates.items()}})
            return
        ws = get_sheet("settings")
        records = ws.get_all_records()
        existing = {r["key"]: idx + 2 for idx, r in enumerate(records)}  # +2 = header offset
        for key, value in updates.items():
            str_val = str(value)
            if key in existing:
                ws.update_cell(existing[key], 2, str_val)
            else:
                ws.append_row([key, str_val])
        _invalidate_sheet_cache("settings")

# ---------------------------------------------------------------------------
# Branches
# ---------------------------------------------------------------------------

def _branch_row(branch_id: int, name: str, rules: dict) -> list:
    return [
        branch_id,
        name,
        rules.get("office_lat", ""),
        rules.get("office_lng", ""),
        rules.get("radius_meters", "100"),
        rules.get("shift_start", "09:00"),
        rules.get("shift_end", "18:00"),
        rules.get("standard_shift_hours", "9"),
        rules.get("working_days", '["Mon","Tue","Wed","Thu","Fri","Sat"]'),
        rules.get("wifi_ip", ""),
        rules.get("wifi_lock_enabled", "0"),
        rules.get("late_policy_type", "office"),
        rules.get("late_grace_minutes", "15"),
        rules.get("late_monthly_allowance", "6"),
    ]


def _migrate_branch_late_policies():
    ws = get_sheet("branches")
    headers = ws.row_values(1)
    if "late_policy_type" not in headers:
        return
    policy_col = headers.index("late_policy_type") + 1
    grace_col = headers.index("late_grace_minutes") + 1
    allowance_col = headers.index("late_monthly_allowance") + 1
    for idx, r in enumerate(ws.get_all_records(), start=2):
        name = str(r.get("name", "")).lower()
        if str(r.get("late_policy_type", "")).strip():
            continue
        if name == "salon":
            ws.update_cell(idx, policy_col, "salon")
            ws.update_cell(idx, grace_col, "0")
            ws.update_cell(idx, allowance_col, "0")
        else:
            ws.update_cell(idx, policy_col, "office")
            ws.update_cell(idx, grace_col, "15")
            ws.update_cell(idx, allowance_col, "6")


def _ensure_default_branches():
    ws = get_sheet("branches")
    records = [dict(r) for r in ws.get_all_records()]
    names = {r.get("name", "").lower() for r in records}
    global_rules = rules_from_global(SettingsSheet.get_all())

    presets = [
        ("Back Office", DEFAULT_BACK_OFFICE_RULES),
        ("Salon", DEFAULT_SALON_RULES),
    ]
    for name, rules in presets:
        if name.lower() not in names:
            new_id = _next_id(ws)
            merged = {**global_rules, **rules}
            ws.append_row(_branch_row(new_id, name, merged))
            names.add(name.lower())

    # Remove legacy Head Office if Back Office exists
    if "back office" in names and "head office" in names:
        for r in records:
            if r.get("name", "").lower() == "head office":
                row_idx = _find_row_index(ws, "id", r.get("id"))
                if row_idx:
                    ws.delete_rows(row_idx)
                break


def _migrate_head_office_employees():
    emp_ws = get_sheet("employees")
    headers = emp_ws.row_values(1)
    if "branch" not in headers:
        return
    branch_col = headers.index("branch") + 1
    records = emp_ws.get_all_records()
    for idx, r in enumerate(records, start=2):
        if str(r.get("branch", "")).strip().lower() == "head office":
            emp_ws.update_cell(idx, branch_col, "Back Office")


def _migrate_employee_salary_column():
    """Add monthly_salary + OT carry-forward columns to employees tab if missing."""
    ws = get_sheet("employees")
    headers = list(ws.row_values(1))
    needed = ["monthly_salary", "prev_ot_hours", "prev_ot_minutes"]
    for col_name in needed:
        if col_name in headers:
            continue
        col = len(headers) + 1
        ws.update_cell(1, col, col_name)
        headers.append(col_name)


def _migrate_employee_lifecycle_columns():
    """Add joining_date + late_monthly_allowance columns if missing."""
    ws = get_sheet("employees")
    headers = list(ws.row_values(1))
    for col_name in ("joining_date", "late_monthly_allowance"):
        if col_name in headers:
            continue
        col = len(headers) + 1
        ws.update_cell(1, col, col_name)
        headers.append(col_name)


class BranchSheet:
    @staticmethod
    def all() -> List[dict]:
        if _using_apps_script():
            return [serialize_branch(dict(r)) for r in _as("branches.all")]
        return [serialize_branch(dict(r)) for r in _get_cached_records("branches")]

    @staticmethod
    def get_by_id(branch_id: int) -> Optional[dict]:
        if _using_apps_script():
            row = _as("branches.get_by_id", {"branch_id": branch_id})
            return serialize_branch(dict(row)) if row else None
        for b in BranchSheet.all():
            if str(b.get("id")) == str(branch_id):
                return b
        return None

    @staticmethod
    def get_by_name(name: str) -> Optional[dict]:
        if _using_apps_script():
            row = _as("branches.get_by_name", {"name": name})
            return serialize_branch(dict(row)) if row else None
        for b in BranchSheet.all():
            if b["name"].lower() == name.lower():
                return b
        return None

    @staticmethod
    def create(name: str) -> dict:
        if _using_apps_script():
            return serialize_branch(dict(_as("branches.create", {"name": name})))
        if BranchSheet.get_by_name(name):
            raise ValueError("Branch already exists")
        ws = get_sheet("branches")
        new_id = _next_id(ws)
        rules = rules_from_global(SettingsSheet.get_all())
        ws.append_row(_branch_row(new_id, name, rules))
        _invalidate_sheet_cache("branches")
        return serialize_branch({"id": new_id, "name": name, **rules})

    @staticmethod
    def update(branch_id: int, fields: dict) -> Optional[dict]:
        if _using_apps_script():
            updates = dict(fields)
            if "working_days" in updates and isinstance(updates["working_days"], list):
                updates["working_days"] = json.dumps(updates["working_days"])
            row = _as("branches.update", {"branch_id": branch_id, "fields": updates})
            return serialize_branch(dict(row)) if row else None
        ws = get_sheet("branches")
        headers = ws.row_values(1)
        row_idx = _find_row_index(ws, "id", branch_id)
        if not row_idx:
            return None
        row = ws.row_values(row_idx)
        rec = _row_to_dict(headers, row)
        updates = {k: v for k, v in fields.items() if k in headers and k not in ("id",)}
        if "working_days" in updates and isinstance(updates["working_days"], list):
            updates["working_days"] = json.dumps(updates["working_days"])
        rec.update(updates)
        ws.update(f"A{row_idx}", [[rec.get(h, "") for h in headers]])
        _invalidate_sheet_cache("branches")
        return serialize_branch(rec)

    @staticmethod
    def delete(branch_id: int) -> bool:
        if _using_apps_script():
            return bool(_as("branches.delete", {"branch_id": branch_id}))
        ws = get_sheet("branches")
        row_idx = _find_row_index(ws, "id", branch_id)
        if not row_idx:
            return False
        ws.delete_rows(row_idx)
        _invalidate_sheet_cache("branches")
        return True


# ---------------------------------------------------------------------------
# Departments
# ---------------------------------------------------------------------------

class DeptSheet:
    @staticmethod
    def all() -> List[dict]:
        if _using_apps_script():
            return [dict(r) for r in _as("departments.all")]
        return [dict(r) for r in _get_cached_records("departments")]
    @staticmethod
    def get_by_name(name: str) -> Optional[dict]:
        for d in DeptSheet.all():
            if d["name"].lower() == name.lower():
                return d
        return None

    @staticmethod
    def create(name: str) -> dict:
        if _using_apps_script():
            return dict(_as("departments.create", {"name": name}))
        if DeptSheet.get_by_name(name):
            raise ValueError("Department already exists")
        ws = get_sheet("departments")
        new_id = _next_id(ws)
        ws.append_row([new_id, name])
        _invalidate_sheet_cache("departments")
        return {"id": new_id, "name": name}

    @staticmethod
    def delete(dept_id: int) -> bool:
        if _using_apps_script():
            return bool(_as("departments.delete", {"dept_id": dept_id}))
        ws = get_sheet("departments")
        row_idx = _find_row_index(ws, "id", dept_id)
        if not row_idx:
            return False
        ws.delete_rows(row_idx)
        _invalidate_sheet_cache("departments")
        return True


# ---------------------------------------------------------------------------
# Notes
# ---------------------------------------------------------------------------

class NoteSheet:
    @staticmethod
    def all(limit: int = 50) -> List[dict]:
        if _using_apps_script():
            return _as("notes.all", {"limit": limit})
        ws = get_sheet("notes")
        records = ws.get_all_records()
        return sorted(records, key=lambda r: r.get("date", ""), reverse=True)[:limit]

    @staticmethod
    def for_date(date_str: str) -> Optional[dict]:
        if _using_apps_script():
            row = _as("notes.for_date", {"date_str": date_str})
            return dict(row) if row else None
        ws = get_sheet("notes")
        matches = [r for r in ws.get_all_records() if str(r.get("date", "")) == date_str]
        return dict(matches[-1]) if matches else None

    @staticmethod
    def create(content: str, posted_by: str, note_date: str) -> dict:
        if _using_apps_script():
            return dict(_as("notes.create", {
                "content": content, "posted_by": posted_by, "note_date": note_date,
            }))
        ws = get_sheet("notes")
        new_id = _next_id(ws)
        now = now_iso()
        ws.append_row([new_id, content, posted_by, note_date, now])
        return {"id": new_id, "content": content, "posted_by": posted_by, "date": note_date, "created_at": now}

    @staticmethod
    def delete(note_id: int) -> bool:
        if _using_apps_script():
            return bool(_as("notes.delete", {"note_id": note_id}))
        ws = get_sheet("notes")
        row_idx = _find_row_index(ws, "id", note_id)
        if not row_idx:
            return False
        ws.delete_rows(row_idx)
        return True


# ---------------------------------------------------------------------------
# Manual salary deductions
# ---------------------------------------------------------------------------

class DeductionSheet:
    @staticmethod
    def all(month: str = "", emp_id: Optional[int] = None) -> List[dict]:
        records = [dict(r) for r in _get_cached_records("deductions")]
        if month:
            records = [r for r in records if str(r.get("month", "")) == month or str(r.get("date", "")).startswith(month)]
        if emp_id is not None:
            records = [r for r in records if str(r.get("emp_id")) == str(emp_id)]
        return sorted(records, key=lambda r: str(r.get("date", "")), reverse=True)

    @staticmethod
    def create(
        emp_id: int,
        emp_name: str,
        amount: float,
        reason: str,
        deduction_date: str,
        created_by: str,
    ) -> dict:
        ws = get_sheet("deductions")
        new_id = _next_id(ws)
        month = deduction_date[:7] if len(deduction_date) >= 7 else ""
        now = now_iso()
        amount = round(float(amount), 2)
        ws.append_row([
            new_id, emp_id, emp_name, amount, reason, deduction_date, created_by, now, month,
        ])
        _invalidate_sheet_cache("deductions")
        return {
            "id": new_id,
            "emp_id": emp_id,
            "emp_name": emp_name,
            "amount": amount,
            "reason": reason,
            "date": deduction_date,
            "created_by": created_by,
            "created_at": now,
            "month": month,
        }

    @staticmethod
    def delete(deduction_id: int) -> bool:
        ws = get_sheet("deductions")
        row_idx = _find_row_index(ws, "id", deduction_id)
        if not row_idx:
            return False
        ws.delete_rows(row_idx)
        _invalidate_sheet_cache("deductions")
        return True

    @staticmethod
    def month_total(emp_id: int, year: int, month: int) -> float:
        key = f"{year}-{month:02d}"
        total = 0.0
        for r in DeductionSheet.all(month=key, emp_id=emp_id):
            try:
                total += float(r.get("amount") or 0)
            except (TypeError, ValueError):
                continue
        return round(total, 2)


# ---------------------------------------------------------------------------
# In-app notifications (lifecycle milestones, etc.)
# ---------------------------------------------------------------------------

class NotificationSheet:
    @staticmethod
    def all(emp_id: Optional[int] = None, unread_only: bool = False, limit: int = 100) -> List[dict]:
        records = [dict(r) for r in _get_cached_records("notifications")]
        if emp_id is not None:
            records = [r for r in records if str(r.get("emp_id")) == str(emp_id)]
        if unread_only:
            records = [r for r in records if str(r.get("read", "")).lower() not in ("1", "true", "yes")]
        records = sorted(records, key=lambda r: str(r.get("created_at", "")), reverse=True)
        return records[:limit]

    @staticmethod
    def create(
        emp_id: int,
        emp_name: str,
        kind: str,
        title: str,
        body: str,
        due_date: str = "",
    ) -> dict:
        ws = get_sheet("notifications")
        # Dedupe same milestone notification for same due date
        for r in ws.get_all_records():
            if (
                str(r.get("emp_id")) == str(emp_id)
                and str(r.get("kind")) == kind
                and str(r.get("due_date", "")) == due_date
            ):
                existing = dict(r)
                existing["_was_created"] = False
                return existing
        new_id = _next_id(ws)
        now = now_iso()
        ws.append_row([new_id, emp_id, emp_name, kind, title, body, due_date, "0", now])
        _invalidate_sheet_cache("notifications")
        return {
            "id": new_id,
            "emp_id": emp_id,
            "emp_name": emp_name,
            "kind": kind,
            "title": title,
            "body": body,
            "due_date": due_date,
            "read": "0",
            "created_at": now,
            "_was_created": True,
        }

    @staticmethod
    def mark_read(notification_id: int) -> bool:
        ws = get_sheet("notifications")
        headers = ws.row_values(1)
        if "read" not in headers:
            return False
        row_idx = _find_row_index(ws, "id", notification_id)
        if not row_idx:
            return False
        col = headers.index("read") + 1
        ws.update_cell(row_idx, col, "1")
        _invalidate_sheet_cache("notifications")
        return True


# ---------------------------------------------------------------------------
# WhatsApp group absence approvals
# ---------------------------------------------------------------------------

class WaApprovalSheet:
    @staticmethod
    def all(month: str = "", emp_id: Optional[int] = None, limit: int = 200) -> List[dict]:
        try:
            records = [dict(r) for r in _get_cached_records("wa_approvals")]
        except Exception:
            return []
        if month:
            records = [
                r for r in records
                if str(r.get("month", "")) == month or str(r.get("date", "")).startswith(month)
            ]
        if emp_id is not None:
            records = [r for r in records if str(r.get("emp_id")) == str(emp_id)]
        records = sorted(records, key=lambda r: str(r.get("created_at", "")), reverse=True)
        return records[:limit]

    @staticmethod
    def for_employee_month(emp_id: int, year: int, month: int) -> Dict[str, dict]:
        """Map date ISO → approval row (matched only)."""
        key = f"{year}-{month:02d}"
        out: Dict[str, dict] = {}
        for r in WaApprovalSheet.all(month=key, emp_id=emp_id, limit=500):
            if str(r.get("match_status") or "") != "matched":
                continue
            d = str(r.get("date") or "")
            if d:
                out[d] = r
        return out

    @staticmethod
    def find_by_message_id(message_id: str) -> Optional[dict]:
        if not message_id:
            return None
        for r in WaApprovalSheet.all(limit=500):
            if str(r.get("message_id") or "") == message_id:
                return r
        return None

    @staticmethod
    def create(row: dict) -> dict:
        ws = get_sheet("wa_approvals")
        # Dedupe by message_id
        msg_id = str(row.get("message_id") or "")
        if msg_id:
            for r in ws.get_all_records():
                if str(r.get("message_id") or "") == msg_id:
                    return dict(r)
        new_id = _next_id(ws)
        date_s = str(row.get("date") or "")
        month = date_s[:7] if len(date_s) >= 7 else ""
        now = now_iso()
        rec = {
            "id": new_id,
            "emp_id": row.get("emp_id") or "",
            "emp_name": row.get("emp_name") or "",
            "date": date_s,
            "type": row.get("type") or "full_day",
            "type_raw": row.get("type_raw") or "",
            "department": row.get("department") or "",
            "reason": row.get("reason") or "",
            "approved_by": row.get("approved_by") or "",
            "handover": row.get("handover") or "",
            "message_id": msg_id,
            "chat_id": row.get("chat_id") or "",
            "raw_body": (row.get("raw_body") or "")[:1500],
            "match_status": row.get("match_status") or "unmatched",
            "mode": row.get("mode") or "TEST",
            "created_at": now,
            "month": month,
        }
        headers = ws.row_values(1) or SHEET_HEADERS["wa_approvals"]
        ws.append_row([rec.get(h, "") for h in headers])
        _invalidate_sheet_cache("wa_approvals")
        return rec


# ---------------------------------------------------------------------------
# Holidays (HR assigns all staff or selected individuals — no tags)
# ---------------------------------------------------------------------------

class HolidaySheet:
    @staticmethod
    def _serialize(record: dict, employees: list[dict] | None = None) -> dict:
        from utils.holiday_utils import serialize_holiday
        return serialize_holiday(dict(record), employees)

    @staticmethod
    def all(month: str = "", employees: list[dict] | None = None) -> List[dict]:
        if _using_apps_script():
            rows = _as("holidays.all", {"month": month})
            return [HolidaySheet._serialize(r, employees) for r in rows]
        records = _get_cached_records("holidays")
        if month:
            records = [r for r in records if str(r.get("month", "")) == month]
        return [HolidaySheet._serialize(r, employees) for r in records]

    @staticmethod
    def get_by_id(holiday_id: int, employees: list[dict] | None = None) -> Optional[dict]:
        if _using_apps_script():
            row = _as("holidays.get_by_id", {"holiday_id": holiday_id})
            return HolidaySheet._serialize(row, employees) if row else None
        for h in HolidaySheet.all(employees=employees):
            if str(h.get("id")) == str(holiday_id):
                return h
        return None

    @staticmethod
    def for_employee_month(emp_id: int, year: int, month: int) -> dict[str, dict]:
        month_key = f"{year}-{month:02d}"
        from utils.holiday_utils import holiday_applies_to_employee
        result: dict[str, dict] = {}
        for h in HolidaySheet.all(month=month_key):
            date_str = str(h.get("date", ""))
            if not date_str.startswith(month_key):
                continue
            if holiday_applies_to_employee(h, emp_id):
                result[date_str] = h
        return result

    @staticmethod
    def create(name: str, date_str: str, scope: str, emp_ids: list[int], created_by: str) -> dict:
        if _using_apps_script():
            row = _as("holidays.create", {
                "name": name, "date_str": date_str, "scope": scope,
                "emp_ids": emp_ids, "created_by": created_by,
            })
            return HolidaySheet.get_by_id(row["id"]) or HolidaySheet._serialize(row)
        ws = get_sheet("holidays")
        new_id = _next_id(ws)
        month = date_str[:7] if len(date_str) >= 7 else ""
        scope = scope if scope in ("all", "selected") else "all"
        ids_json = json.dumps([int(x) for x in emp_ids]) if scope == "selected" else "[]"
        now = now_iso()
        ws.append_row([new_id, name, month, date_str, scope, ids_json, now, created_by])
        return HolidaySheet.get_by_id(new_id) or {
            "id": new_id, "name": name, "month": month, "date": date_str,
            "scope": scope, "emp_ids": parse_emp_ids_local(ids_json),
            "created_at": now, "created_by": created_by,
        }

    @staticmethod
    def update(holiday_id: int, fields: dict) -> Optional[dict]:
        if _using_apps_script():
            updates = dict(fields)
            row = _as("holidays.update", {"holiday_id": holiday_id, "fields": updates})
            return HolidaySheet.get_by_id(holiday_id) if row else None
        ws = get_sheet("holidays")
        headers = ws.row_values(1)
        row_idx = _find_row_index(ws, "id", holiday_id)
        if not row_idx:
            return None
        row = ws.row_values(row_idx)
        rec = _row_to_dict(headers, row)
        updates = {k: v for k, v in fields.items() if k in headers and k != "id"}
        if "emp_ids" in updates and isinstance(updates["emp_ids"], list):
            updates["emp_ids"] = json.dumps([int(x) for x in updates["emp_ids"]])
        if "date" in updates:
            updates["month"] = str(updates["date"])[:7]
        rec.update(updates)
        ws.update(f"A{row_idx}", [[rec.get(h, "") for h in headers]])
        return HolidaySheet.get_by_id(holiday_id)

    @staticmethod
    def delete(holiday_id: int) -> bool:
        if _using_apps_script():
            return bool(_as("holidays.delete", {"holiday_id": holiday_id}))
        ws = get_sheet("holidays")
        row_idx = _find_row_index(ws, "id", holiday_id)
        if not row_idx:
            return False
        ws.delete_rows(row_idx)
        return True


def parse_emp_ids_local(raw) -> list[int]:
    from utils.holiday_utils import parse_emp_ids
    return parse_emp_ids(raw)


# ---------------------------------------------------------------------------
# Leave requests (employee apply → HR approval pending)
# ---------------------------------------------------------------------------

class LeaveSheet:
    @staticmethod
    def _serialize(record: dict) -> dict:
        from utils.leave_utils import serialize_leave
        return serialize_leave(dict(record))

    @staticmethod
    def for_employee(emp_id: int) -> List[dict]:
        if _using_apps_script():
            return [LeaveSheet._serialize(r) for r in _as("leaves.for_employee", {"emp_id": emp_id})]
        ws = get_sheet("leave_requests")
        records = [
            LeaveSheet._serialize(r)
            for r in ws.get_all_records()
            if str(r.get("emp_id")) == str(emp_id)
        ]
        return sorted(records, key=lambda r: r.get("created_at", ""), reverse=True)

    @staticmethod
    def has_overlap(emp_id: int, dates: List[str]) -> bool:
        if _using_apps_script():
            return bool(_as("leaves.has_overlap", {"emp_id": emp_id, "dates": dates}))
        date_set = set(dates)
        for leave in LeaveSheet.for_employee(emp_id):
            if str(leave.get("status", "")).lower() == "rejected":
                continue
            existing = set(leave.get("dates") or [])
            if date_set & existing:
                return True
        return False

    @staticmethod
    def create(
        emp_id: int,
        emp_name: str,
        branch: str,
        leave_type: str,
        dates: List[str],
        reason: str,
        status: str = "pending",
    ) -> dict:
        status = (status or "pending").strip().lower()
        if status not in ("pending", "approved", "rejected"):
            status = "pending"
        if _using_apps_script():
            return LeaveSheet._serialize(_as("leaves.create", {
                "emp_id": emp_id, "emp_name": emp_name, "branch": branch,
                "leave_type": leave_type, "dates": dates, "reason": reason,
                "status": status,
            }))
        ws = get_sheet("leave_requests")
        new_id = _next_id(ws)
        now = now_iso()
        dates_json = json.dumps(dates)
        ws.append_row([
            new_id, emp_id, emp_name, branch, leave_type,
            dates_json, reason, status, now,
        ])
        _invalidate_sheet_cache("leave_requests")
        return LeaveSheet._serialize({
            "id": new_id, "emp_id": emp_id, "emp_name": emp_name, "branch": branch,
            "leave_type": leave_type, "dates": dates_json, "reason": reason,
            "status": status, "created_at": now,
        })

    @staticmethod
    def set_status(leave_id: int, status: str) -> Optional[dict]:
        status = (status or "").strip().lower()
        if status not in ("pending", "approved", "rejected"):
            return None
        ws = get_sheet("leave_requests")
        headers = ws.row_values(1)
        if "status" not in headers:
            return None
        row_idx = _find_row_index(ws, "id", leave_id)
        if not row_idx:
            return None
        col = headers.index("status") + 1
        ws.update_cell(row_idx, col, status)
        _invalidate_sheet_cache("leave_requests")
        row = ws.row_values(row_idx)
        return LeaveSheet._serialize(_row_to_dict(headers, row))

    @staticmethod
    def upsert_whatsapp_approval(
        emp_id: int,
        emp_name: str,
        branch: str,
        date_iso: str,
        wa_type: str,
        reason: str,
        approved_by: str = "",
    ) -> dict:
        """Map a WhatsApp group approval into leave_requests (approved).

        - Approves any overlapping pending leave for that date
        - Creates an approved leave row if none exists yet
        """
        dates = [date_iso]
        tag = "half-day" if wa_type == "half_day" else "full-day"
        reason_bits = [f"[WhatsApp {tag}]"]
        if reason:
            reason_bits.append(reason)
        if approved_by:
            reason_bits.append(f"Approved by: {approved_by}")
        full_reason = " | ".join(reason_bits)

        approved_existing = []
        for leave in LeaveSheet.for_employee(emp_id):
            leave_dates = set(leave.get("dates") or [])
            if date_iso not in leave_dates:
                continue
            st = str(leave.get("status") or "").lower()
            if st == "rejected":
                continue
            if st == "pending":
                updated = LeaveSheet.set_status(int(leave["id"]), "approved")
                if updated:
                    approved_existing.append(updated)
            else:
                approved_existing.append(leave)

        if approved_existing:
            return {
                "action": "approved_existing",
                "leave": approved_existing[0],
                "count": len(approved_existing),
            }

        created = LeaveSheet.create(
            emp_id=emp_id,
            emp_name=emp_name,
            branch=branch or "",
            leave_type="single",
            dates=dates,
            reason=full_reason,
            status="approved",
        )
        return {"action": "created", "leave": created, "count": 1}


# ---------------------------------------------------------------------------
# Reports metadata
# ---------------------------------------------------------------------------

class ReportSheet:
    @staticmethod
    def all() -> List[dict]:
        if _using_apps_script():
            return _as("reports.all")
        ws = get_sheet("reports")
        return sorted(ws.get_all_records(), key=lambda r: r.get("generated_at", ""), reverse=True)

    @staticmethod
    def create(name: str, rtype: str, month: str, branch: str, department: str, file_path: str) -> dict:
        if _using_apps_script():
            return dict(_as("reports.create", {
                "name": name, "type": rtype, "month": month,
                "branch": branch, "department": department, "file_path": file_path,
            }))
        ws = get_sheet("reports")
        new_id = _next_id(ws)
        now = now_iso()
        ws.append_row([new_id, name, rtype, month, branch, department, now, file_path])
        return {"id": new_id, "name": name, "type": rtype, "month": month,
                "branch": branch, "department": department, "generated_at": now, "file_path": file_path}

    @staticmethod
    def get_by_id(report_id: int) -> Optional[dict]:
        if _using_apps_script():
            row = _as("reports.get_by_id", {"report_id": report_id})
            return dict(row) if row else None
        ws = get_sheet("reports")
        for r in ws.get_all_records():
            if str(r.get("id")) == str(report_id):
                return dict(r)
        return None

    @staticmethod
    def delete(report_id: int) -> bool:
        if _using_apps_script():
            return bool(_as("reports.delete", {"report_id": report_id}))
        ws = get_sheet("reports")
        row_idx = _find_row_index(ws, "id", report_id)
        if not row_idx:
            return False
        ws.delete_rows(row_idx)
        return True
