"""
ZKTeco ADMS / eSSL AiFace push protocol receiver (VPS-only).

No salon PC or always-on bridge. Configure on device:
  COMM → Cloud Server Setting
  Server: 103.204.169.245
  Port: 8002
  HTTPS: OFF

Flow: face scan → device pushes to VPS over internet → Raw_Attendance → attendance_YYYY-MM
"""

import json
import logging
import traceback
from datetime import datetime, timezone, timedelta

from fastapi import APIRouter, Request, Response, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from models.sheets import SettingsSheet
from utils.scanner_auto_map import auto_map_users
from utils.scanner_parse import parse_attlog_body, parse_user_body, parse_user_line
from utils.scanner_user_cache import merge_scanner_user_cache
from utils.adms_command_queue import compose_getrequest_response
from utils.raw_attendance_sheet import append_scanner_rows
from utils.map_raw_attendance import map_pending_raw_to_attendance

router = APIRouter()

DEVICE_SN = "AYTD26044332"
IST = timezone(timedelta(hours=5, minutes=30))
logger = logging.getLogger("uvicorn.error")


def _cloudtime() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S")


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


def _ingest_attlog(
    rows: list[dict],
    source: str,
    device_sn: str = DEVICE_SN,
    map_after: bool = True,
) -> dict:
    """Write punches to Raw_Attendance, then map into monthly attendance tabs."""
    if not rows:
        return {"ok": True, "raw": {"inserted": 0, "duplicates": 0}, "mapped": {"written": 0}}
    try:
        result = append_scanner_rows(rows, device_sn=device_sn)
        mapped = {"written": 0}
        if map_after:
            try:
                mapped = map_pending_raw_to_attendance(limit=300, fresh_raw=True)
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
        return {"ok": True, "raw": result, "mapped": mapped}
    except Exception as exc:
        _log_device_event("error", str(exc))
        logger.exception(
            "scanner attendance ingest failed source=%s sn=%s",
            source,
            device_sn,
        )
        try:
            SettingsSheet.set(
                "last_scanner_error",
                json.dumps({"error": str(exc), "trace": traceback.format_exc()[-400:]}),
            )
        except Exception:
            pass
        return {"ok": False, "error": str(exc)}


def _sa_a120_rows(payload: dict) -> list[dict]:
    records = payload.get("record")
    if not isinstance(records, list):
        raise ValueError("sendlog.record must be an array")

    rows = []
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            raise ValueError(f"sendlog.record[{index}] must be an object")
        pin = record.get("enrollid")
        timestamp = record.get("time")
        if pin is None or not str(pin).strip():
            raise ValueError(f"sendlog.record[{index}].enrollid is required")
        if not timestamp or not str(timestamp).strip():
            raise ValueError(f"sendlog.record[{index}].time is required")
        rows.append(
            {
                "scanner_user_id": str(pin),
                "name": str(record.get("name") or ""),
                "timestamp": str(timestamp),
                "punch_type": "out" if str(record.get("inout")) == "1" else "in",
                "verify_mode": (
                    "" if record.get("mode") is None else str(record.get("mode"))
                ),
                "event": (
                    "" if record.get("event") is None else str(record.get("event"))
                ),
            }
        )
    return rows


async def _handle_sa_a120_socket(websocket: WebSocket) -> None:
    await websocket.accept()
    client = websocket.client.host if websocket.client else "unknown"
    registered_sn: str | None = None
    logger.info("SA-A120 websocket connected client=%s path=%s", client, websocket.url.path)

    try:
        while True:
            raw = await websocket.receive_text()
            try:
                payload = json.loads(raw)
            except json.JSONDecodeError:
                logger.warning("SA-A120 invalid JSON client=%s bytes=%d", client, len(raw))
                await websocket.send_json(
                    {"ret": "error", "result": False, "reason": "invalid json"}
                )
                continue

            if not isinstance(payload, dict):
                await websocket.send_json(
                    {"ret": "error", "result": False, "reason": "JSON object required"}
                )
                continue

            cmd = str(payload.get("cmd") or "").strip().lower()
            sn = str(payload.get("sn") or registered_sn or "").strip()
            logger.info(
                "SA-A120 message client=%s cmd=%s sn=%s bytes=%d keys=%s",
                client,
                cmd or "-",
                sn or "-",
                len(raw),
                sorted(payload.keys()),
            )

            if cmd == "reg":
                if sn != DEVICE_SN:
                    logger.warning("SA-A120 registration rejected client=%s sn=%s", client, sn)
                    await websocket.send_json(
                        {
                            "ret": "reg",
                            "result": False,
                            "reason": "unknown serial number",
                        }
                    )
                    await websocket.close(code=1008)
                    return

                registered_sn = sn
                devinfo = payload.get("devinfo")
                logger.info(
                    "SA-A120 registered client=%s sn=%s devinfo=%s",
                    client,
                    sn,
                    devinfo if isinstance(devinfo, dict) else {},
                )
                await websocket.send_json(
                    {
                        "ret": "reg",
                        "result": True,
                        "cloudtime": _cloudtime(),
                        "nosenduser": True,
                    }
                )
                continue

            if cmd == "sendlog":
                if registered_sn != DEVICE_SN:
                    await websocket.send_json(
                        {
                            "ret": "sendlog",
                            "result": False,
                            "reason": "device not registered",
                        }
                    )
                    continue

                try:
                    rows = _sa_a120_rows(payload)
                except ValueError as exc:
                    logger.warning(
                        "SA-A120 invalid sendlog client=%s sn=%s error=%s",
                        client,
                        registered_sn,
                        exc,
                    )
                    await websocket.send_json(
                        {"ret": "sendlog", "result": False, "reason": str(exc)}
                    )
                    continue

                result = await run_in_threadpool(
                    _ingest_attlog,
                    rows,
                    "sa-a120-websocket",
                    registered_sn,
                    False,
                )
                if not result.get("ok"):
                    await websocket.send_json(
                        {
                            "ret": "sendlog",
                            "result": False,
                            "reason": "attendance ingest failed",
                        }
                    )
                    continue

                logger.info(
                    "SA-A120 sendlog accepted client=%s sn=%s count=%d inserted=%s duplicates=%s",
                    client,
                    registered_sn,
                    len(rows),
                    result.get("raw", {}).get("inserted", 0),
                    result.get("raw", {}).get("duplicates", 0),
                )
                await websocket.send_json(
                    {
                        "ret": "sendlog",
                        "result": True,
                        "count": len(rows),
                        "logindex": payload.get("logindex", 0),
                        "cloudtime": _cloudtime(),
                        "access": 1,
                    }
                )
                continue

            logger.warning(
                "SA-A120 unsupported command client=%s sn=%s cmd=%s",
                client,
                registered_sn or sn or "-",
                cmd or "-",
            )
            await websocket.send_json(
                {
                    "ret": cmd or "error",
                    "result": False,
                    "reason": "unsupported command",
                }
            )
    except WebSocketDisconnect:
        logger.info("SA-A120 websocket disconnected client=%s sn=%s", client, registered_sn or "-")
    except Exception:
        logger.exception(
            "SA-A120 websocket failure client=%s sn=%s",
            client,
            registered_sn or "-",
        )
        try:
            await websocket.close(code=1011)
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


@router.websocket("/")
@router.websocket("/ws")
async def sa_a120_websocket(websocket: WebSocket):
    """
    SA-A120 WebSocket+JSON receiver.

    The root route supports scanners configured with only an IP and port;
    /ws is also available for explicit WebSocket clients and diagnostics.
    """
    await _handle_sa_a120_socket(websocket)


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
    Device heartbeat poll.
    Yunatt / AiFace firmware expects GET OPTION FROM here to begin ATTLOG upload.
    """
    sn = request.query_params.get("SN", DEVICE_SN)
    # Log at most every ~5 minutes (avoid Sheets quota from Settings writes).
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
    # Options + VPS pull commands (QUERY ATTLOG / CHECK) on each heartbeat.
    body = compose_getrequest_response(sn, _push_options(sn))
    return Response(content=body, media_type="text/plain")


@router.api_route("/iclock/registry", methods=["GET", "POST"])
async def iclock_registry(request: Request):
    """Device registration handshake (some firmware requires this before ATTLOG)."""
    sn = request.query_params.get("SN", DEVICE_SN)
    _log_device_event("registry", f"register from {sn}")
    return _plain_ok()


@router.api_route("/iclock/devicecmd", methods=["POST"])
async def iclock_devicecmd(request: Request):
    sn = request.query_params.get("SN", DEVICE_SN)
    try:
        raw = (await request.body()).decode("utf-8", errors="replace")
        _log_device_event(
            "devicecmd",
            raw[:400] or "empty",
            {"sn": sn},
        )
    except Exception:
        pass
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
