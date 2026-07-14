"""
ZKTeco ADMS / eSSL AiFace push protocol receiver.

Configure on device: COMM → Cloud Server Setting
  Server: 103.204.169.245
  Port: 8002
  HTTPS: OFF
  Path: /iclock/cdata  (device default)

Flow: face scan → internet → VPS → Raw_Attendance → monthly attendance_YYYY-MM
"""

import json
import traceback
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Request, Response

from models.sheets import SettingsSheet
from utils.scanner_auto_map import auto_map_users
from utils.scanner_parse import parse_attlog_body, parse_user_body, parse_user_line
from utils.scanner_user_cache import merge_scanner_user_cache
from utils.raw_attendance_sheet import append_scanner_rows
from utils.map_raw_attendance import map_pending_raw_to_attendance

router = APIRouter()

DEVICE_SN = "AYTD26044332"
IST = timezone(timedelta(hours=5, minutes=30))


def _push_options(sn: str) -> str:
    return (
        f"GET OPTION FROM: {sn}\r\n"
        "ATTLOGStamp=0\r\n"
        "OPERLOGStamp=0\r\n"
        "BIODATAStamp=0\r\n"
        "ATTPHOTOStamp=0\r\n"
        "ErrorDelay=30\r\n"
        "Delay=5\r\n"
        "Realtime=1\r\n"
        "TransFlag=TransData AttLog OpLog AttPhoto EnrollUser ChgUser\r\n"
        "TimeZone=5.30\r\n"
        "ServerVer=3.0.1\r\n"
        "PushProtVer=2.4.1\r\n"
        "OK\r\n"
    )


def _log_device_event(kind: str, detail: str, extra: dict | None = None) -> None:
    try:
        payload = {
            "at": datetime.now(IST).isoformat(),
            "kind": kind,
            "detail": detail[:500],
        }
        if extra:
            payload.update(extra)
        SettingsSheet.set("last_scanner_device_event", json.dumps(payload))
    except Exception:
        pass


def _ingest_attlog(rows: list[dict], source: str) -> None:
    """Write punches to Raw_Attendance, then map into monthly attendance tabs."""
    if not rows:
        return
    try:
        result = append_scanner_rows(rows, device_sn=DEVICE_SN)
        mapped = {"written": 0}
        try:
            mapped = map_pending_raw_to_attendance(limit=300)
        except Exception as map_exc:
            _log_device_event("map_error", str(map_exc))
        _log_device_event(
            "attlog",
            f"raw +{result.get('inserted', 0)} mapped +{mapped.get('written', 0)}",
            {
                "duplicates": result.get("duplicates", 0),
                "received": result.get("received", 0),
                "mapped": mapped,
                "source": source,
            },
        )
        SettingsSheet.set("last_scanner_sync", datetime.now(IST).isoformat())
    except Exception as exc:
        _log_device_event("error", str(exc))
        try:
            SettingsSheet.set(
                "last_scanner_error",
                json.dumps({"error": str(exc), "trace": traceback.format_exc()[-400:]}),
            )
        except Exception:
            pass


def _sync_users(body: str, source: str) -> None:
    users = parse_user_body(body)
    if not users:
        for line in body.replace("\r\n", "\n").split("\n"):
            if "PIN=" in line.upper() or ("\t" in line and not line.upper().startswith("OPLOG")):
                row = parse_user_line(line)
                if row and row.get("name"):
                    users.append(row)
    if not users:
        return
    merge_scanner_user_cache(users)
    mapped = auto_map_users(users, branch="Salon")
    _log_device_event(
        "users",
        f"synced {len(users)} user(s), mapped {mapped.get('added', 0)} new",
        {"total_map": mapped.get("total", 0)},
    )


def _plain_ok() -> Response:
    # ZKTeco ADMS expects plain text "OK" (CRLF), never JSON.
    return Response(content="OK\r\n", media_type="text/plain")


@router.api_route("/iclock/cdata", methods=["GET", "POST"])
async def iclock_cdata(request: Request):
    sn = request.query_params.get("SN", DEVICE_SN)
    table = (request.query_params.get("table") or "").upper()
    options = request.query_params.get("options")

    if request.method == "GET" and options == "all":
        _log_device_event("handshake", f"options from {sn}")
        return Response(content=_push_options(sn), media_type="text/plain")

    if request.method == "POST":
        body = (await request.body()).decode("utf-8", errors="replace")
        _log_device_event(
            "cdata",
            f"POST table={table or '-'} bytes={len(body)}",
            {"sn": sn},
        )

        if table in ("USER", "OPERLOG"):
            _sync_users(body, source=f"iclock-{table.lower()}")
            return _plain_ok()

        if table == "ATTLOG" or table == "":
            rows = parse_attlog_body(body)
            _ingest_attlog(rows, source="iclock")
            if table == "" and body.strip() and not rows:
                _sync_users(body, source="iclock-body")
            return _plain_ok()

        return _plain_ok()

    return _plain_ok()


@router.api_route("/iclock/getrequest", methods=["GET", "POST"])
async def iclock_getrequest(request: Request):
    """
    Device heartbeat poll. Idle response must be plain OK.
    Do NOT spam DATA QUERY every poll — some firmwares then stop ATTLOG push.
    """
    sn = request.query_params.get("SN", DEVICE_SN)
    # Avoid Sheets writes on every heartbeat (quota killer). Log at most every ~5 minutes.
    try:
        raw = SettingsSheet.get("last_scanner_device_event", "")
        should_log = True
        if raw:
            prev = json.loads(raw)
            at = str(prev.get("at") or "")
            if at:
                from datetime import datetime as _dt
                try:
                    prev_at = _dt.fromisoformat(at)
                    should_log = (datetime.now(IST) - prev_at).total_seconds() >= 300
                except Exception:
                    should_log = True
        if should_log:
            _log_device_event("poll", f"getrequest from {sn}")
    except Exception:
        pass
    return _plain_ok()


@router.api_route("/iclock/devicecmd", methods=["POST"])
async def iclock_devicecmd(request: Request):
    return _plain_ok()


@router.api_route("/iclock/attLog", methods=["POST"])
async def iclock_attlog_json(request: Request):
    """JSON attendance push (some AiFace firmware versions)."""
    try:
        payload = json.loads((await request.body()).decode("utf-8", errors="replace") or "[]")
        items = payload if isinstance(payload, list) else payload.get("logs", [payload])
        rows = []
        for item in items:
            if not item:
                continue
            rows.append({
                "scanner_user_id": str(item.get("userId") or item.get("pin") or item.get("id", "")),
                "name": item.get("name") or item.get("userName"),
                "timestamp": item.get("time") or item.get("timestamp"),
                "punch_type": "auto",
            })
        _ingest_attlog(rows, source="iclock-json")
    except Exception as exc:
        _log_device_event("error", f"json attlog: {exc}")
    return Response(content='{"Ret_code":0,"msg":"ok"}', media_type="application/json")
