import logging

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
from pathlib import Path
from utils.datetime_utils import now_iso
from routers import auth, employees, attendance, settings, reports, notes, holidays, leaves, iclock, payroll, deductions, lifecycle, whatsapp
from models.sheets import init_sheets, get_datastore_info
from models.apps_script_client import AppsScriptError

FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
logger = logging.getLogger("uvicorn.error")

@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        init_sheets()
    except Exception as exc:
        print(f"init_sheets failed: {exc}")
    yield

app = FastAPI(title="Attendance System API", lifespan=lifespan)

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, AppsScriptError):
        return JSONResponse(
            status_code=503,
            content={"detail": f"Apps Script unavailable: {exc}"},
        )
    detail = str(exc)
    if "429" in detail and "sheets.googleapis.com" in detail:
        return JSONResponse(
            status_code=503,
            content={
                "detail": (
                    "Google Sheets API quota exceeded (too many requests). "
                    "Wait a minute and try again. If this keeps happening, "
                    "slow down sync jobs or raise the Sheets API quota in Google Cloud."
                )
            },
        )
    return JSONResponse(status_code=500, content={"detail": detail})

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router,       prefix="/api/auth",       tags=["auth"])
app.include_router(employees.router,  prefix="/api/employees",  tags=["employees"])
app.include_router(attendance.router, prefix="/api/attendance", tags=["attendance"])
app.include_router(settings.router,   prefix="/api/settings",   tags=["settings"])
app.include_router(reports.router,    prefix="/api/reports",    tags=["reports"])
app.include_router(notes.router,      prefix="/api/notes",      tags=["notes"])
app.include_router(holidays.router,   prefix="/api/holidays",   tags=["holidays"])
app.include_router(leaves.router,     prefix="/api/leaves",     tags=["leaves"])
app.include_router(payroll.router,    prefix="/api/payroll",    tags=["payroll"])
app.include_router(deductions.router, prefix="/api/deductions", tags=["deductions"])
app.include_router(lifecycle.router,  prefix="/api/lifecycle",  tags=["lifecycle"])
app.include_router(whatsapp.router,   prefix="/api/whatsapp",   tags=["whatsapp"])
app.include_router(iclock.router,     prefix="/api",            tags=["iclock"])
# Face scanner devices push to /iclock/* (no /api prefix) per ZKTeco ADMS default
app.include_router(iclock.router,     prefix="",                tags=["iclock-device"])


@app.websocket("/pub/chat")
async def pub_chat_websocket(websocket: WebSocket):
    """
    Live-app chat/presence socket.

    Starlette returns 403 for unmatched WebSocket paths. After SA-A120 added
    / and /ws handlers, clients upgrading to /pub/chat were rejected because
    this route was missing. Accept and keep the socket open; no auth.
    """
    await websocket.accept()
    client = websocket.client.host if websocket.client else "unknown"
    logger.info("pub/chat websocket connected client=%s", client)
    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            # Keepalive / presence clients may send text or bytes; ignore payload.
            if message.get("type") == "websocket.receive" and "text" in message:
                text = (message.get("text") or "").strip()
                if text in {"ping", "PING"}:
                    await websocket.send_text("pong")
    except WebSocketDisconnect:
        logger.info("pub/chat websocket disconnected client=%s", client)
    except Exception:
        logger.exception("pub/chat websocket failure client=%s", client)
        try:
            await websocket.close(code=1011)
        except Exception:
            pass


@app.get("/api/health")
def health():
    info = get_datastore_info()
    sheet_id = info.get("spreadsheet_id")
    connected = info.get("type") in ("google_sheets", "apps_script") and not info.get("connection_error")
    # Avoid a Sheets read on every health poll (was blowing API quota).
    timestamp = now_iso({})
    timezone = "Asia/Kolkata"
    return {
        "status": "ok" if connected else "degraded",
        "timestamp": timestamp,
        "timezone": timezone,
        **info,
        "spreadsheet_url": f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit" if sheet_id else None,
        "setup_hint": (
            "Place service_account.json on the VPS (or set GOOGLE_SHEETS_CREDS_B64) "
            "and share the spreadsheet with the service account as Editor."
            if info.get("type") == "disconnected" and not info.get("connection_error")
            else (
                f"Apps Script error: {info.get('connection_error')}"
                if info.get("type") == "disconnected" and info.get("connection_error")
                else (
                    f"Share your spreadsheet with {info.get('service_account_email')} as Editor"
                    if info.get("connection_error") and info.get("service_account_email")
                    else (
                        f"Sheets connection error: {info.get('connection_error')}"
                        if info.get("connection_error")
                        else None
                    )
                )
            )
        ),
    }

# Serve built React app (VPS / local production)
if FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}")
    async def spa_fallback(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("iclock"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        file_path = FRONTEND_DIST / full_path
        if full_path and file_path.is_file():
            return FileResponse(file_path)
        return FileResponse(FRONTEND_DIST / "index.html")
