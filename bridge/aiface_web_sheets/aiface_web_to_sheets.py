#!/usr/bin/env python3
"""
AiFace newest-log sync -> Google Sheets.

Important firmware behavior confirmed from the device:
- getlog(index=0) returns the NEWEST attendance records first.
- New punches are inserted at the top of the log.
- The response "count" increases when new punches are added.
- A large index points farther back into OLD history; it is not an append cursor.

This connector therefore tracks the previous total count. If count increases
from L to C, the newest C-L rows at index 0 are the new attendance records.

Safety:
- Uses only the read-only getlog command.
- Does not delete logs, edit users, download biometric templates, or alter
  device/network/Yunatt settings.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List

import requests
from dotenv import load_dotenv


LOG = logging.getLogger("aiface_live_connector")


def env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    device_ip: str
    device_password: str
    expected_serial: str
    request_timeout: int
    apps_script_url: str
    ingest_secret: str
    spreadsheet_id: str
    service_account_json: Path
    poll_interval_seconds: int
    google_batch_size: int
    max_pages_per_cycle: int
    state_db: Path
    device_port: int = 80
    # Full origin for Cloudflare Tunnel, e.g. https://aiface-xxxx.trycloudflare.com
    # When set, overrides device_ip/port for API calls.
    device_base_url: str = ""

    @property
    def device_api_url(self) -> str:
        base = (self.device_base_url or "").strip().rstrip("/")
        if base:
            return f"{base}/api"
        if int(self.device_port) == 80:
            return f"http://{self.device_ip}/api"
        return f"http://{self.device_ip}:{int(self.device_port)}/api"

    @property
    def use_direct_sheets(self) -> bool:
        return bool(self.spreadsheet_id and self.service_account_json.exists())

    @classmethod
    def from_env(cls) -> "Settings":
        sa = Path(
            os.getenv(
                "GOOGLE_SERVICE_ACCOUNT_JSON",
                str(
                    Path(__file__).resolve().parents[2]
                    / "backend"
                    / "service_account.json"
                ),
            )
        ).resolve()
        settings = cls(
            device_ip=os.getenv("AIFACE_IP", "192.168.5.229").strip(),
            device_password=os.getenv("AIFACE_WEB_PASSWORD", "").strip(),
            expected_serial=os.getenv("AIFACE_SN", "AYTD26044332").strip(),
            request_timeout=env_int("REQUEST_TIMEOUT_SECONDS", 20),
            apps_script_url=os.getenv("APPS_SCRIPT_URL", "").strip(),
            ingest_secret=os.getenv("INGEST_SECRET", "").strip(),
            spreadsheet_id=os.getenv(
                "GOOGLE_SPREADSHEET_ID",
                "1vRNv44R5SohaZVMiFGbGntevFS1rs9yhsiCtnHXb5hE",
            ).strip(),
            service_account_json=sa,
            poll_interval_seconds=max(15, env_int("POLL_INTERVAL_SECONDS", 60)),
            google_batch_size=max(
                1, min(1000, env_int("GOOGLE_BATCH_SIZE", 500))
            ),
            max_pages_per_cycle=max(
                1, env_int("MAX_PAGES_PER_CYCLE", 20)
            ),
            state_db=Path(
                os.getenv("STATE_DB", "aiface_live_count_state.db")
            ).resolve(),
            device_port=env_int("AIFACE_PORT", 80),
            device_base_url=os.getenv("AIFACE_BASE_URL", "").strip(),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        missing = []
        if not self.device_password:
            missing.append("AIFACE_WEB_PASSWORD")
        if not self.use_direct_sheets:
            if not self.apps_script_url:
                missing.append("APPS_SCRIPT_URL (or set GOOGLE_SPREADSHEET_ID + service account)")
            if not self.ingest_secret:
                missing.append("INGEST_SECRET")
        if missing:
            raise ValueError(
                "Missing required .env value(s): " + ", ".join(missing)
            )


def trigger_vps_map_raw() -> None:
    """Ask the VPS to map Raw_Attendance → monthly attendance (never map locally)."""
    import time

    import requests

    # Prefer direct VPS HTTP (faster / fewer TLS hops than sslip.io).
    base = (
        os.getenv("VPS_MAP_URL", "http://103.204.169.245:8002")
        .strip()
        .rstrip("/")
    )
    secret = (
        os.getenv("MAP_RAW_SECRET", "").strip()
        or os.getenv("INGEST_SECRET", "").strip()
    )
    if not secret:
        LOG.warning("MAP_RAW_SECRET not set — cannot trigger VPS mapper")
        return
    url = f"{base}/api/attendance/map-raw-internal"
    last_err = ""
    for attempt in range(1, 4):
        resp = requests.post(
            url,
            headers={"X-Map-Secret": secret},
            timeout=90,
        )
        if resp.status_code < 400:
            data = {}
            try:
                data = resp.json()
            except Exception:
                pass
            LOG.info(
                "VPS mapped Raw→attendance: written=%s unmatched=%s",
                data.get("written"),
                data.get("unmatched"),
            )
            return
        last_err = f"{resp.status_code}: {resp.text[:300]}"
        # Sheets quota / transient — wait and retry
        if resp.status_code in (429, 500, 503) and attempt < 3:
            LOG.warning("VPS map attempt %s failed (%s); retrying…", attempt, last_err[:120])
            time.sleep(20 * attempt)
            continue
        break
    LOG.error("VPS map trigger failed %s", last_err)



class State:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.execute(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        self.db.execute(
            """
            CREATE TABLE IF NOT EXISTS sent_records (
                record_id TEXT PRIMARY KEY,
                sent_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )
        self.db.commit()

    def get_int(self, key: str) -> int | None:
        row = self.db.execute(
            "SELECT value FROM settings WHERE key = ?", (key,)
        ).fetchone()
        return int(row[0]) if row else None

    def set_int(self, key: str, value: int) -> None:
        self.db.execute(
            """
            INSERT INTO settings(key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, str(value)),
        )
        self.db.commit()

    def is_sent(self, record_id: str) -> bool:
        return self.db.execute(
            "SELECT 1 FROM sent_records WHERE record_id = ? LIMIT 1",
            (record_id,),
        ).fetchone() is not None

    def mark_sent(self, record_ids: Iterable[str]) -> None:
        self.db.executemany(
            "INSERT OR IGNORE INTO sent_records(record_id) VALUES (?)",
            ((record_id,) for record_id in record_ids),
        )
        self.db.commit()

    def reset_baseline(self) -> None:
        self.db.execute(
            "DELETE FROM settings WHERE key = 'last_total_count'"
        )
        self.db.commit()

    def close(self) -> None:
        self.db.close()


class AiFaceClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = requests.Session()
        self.session.headers.update({
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": "application/json",
            "Origin": f"http://{settings.device_ip}",
            "Referer": f"http://{settings.device_ip}/logview.html",
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": "AiFace-Live-Google-Sheets-Connector/3.0",
        })
        self.session.cookies.set(
            "lang", "English", domain=settings.device_ip, path="/"
        )
        self.session.cookies.set(
            "pwd",
            settings.device_password,
            domain=settings.device_ip,
            path="/",
        )
        self.session.cookies.set(
            "deviceid", "1", domain=settings.device_ip, path="/"
        )
        self._session_ready = False

    def _ensure_session(self) -> None:
        if self._session_ready:
            return
        base = f"http://{self.settings.device_ip}"
        try:
            self.session.get(f"{base}/logview.html", timeout=self.settings.request_timeout)
        except Exception:
            pass
        self._session_ready = True

    def get_logs(self, index: int) -> Dict[str, Any]:
        self._ensure_session()
        response = self.session.post(
            self.settings.device_api_url,
            json={
                "password": self.settings.device_password,
                "cmd": "getlog",
                "index": int(index),
            },
            timeout=self.settings.request_timeout,
            allow_redirects=False,
        )
        # Some LAN gateways (e.g. 192.168.5.1) redirect HTTP→HTTPS; never follow that.
        if response.status_code in (301, 302, 303, 307, 308):
            loc = response.headers.get("Location", "")
            raise RuntimeError(
                f"Device API redirected to {loc or 'unknown'} — "
                f"check AIFACE_IP is the scanner, not the router."
            )
        if response.status_code >= 400:
            raise RuntimeError(
                f"Device API HTTP {response.status_code}: {response.text[:300]}"
            )
        response.raise_for_status()

        try:
            data = response.json()
        except ValueError as exc:
            raise RuntimeError(
                f"Device returned non-JSON content: {response.text[:300]}"
            ) from exc

        if data.get("result") is not True or data.get("ret") != "getlog":
            raise RuntimeError(f"Device rejected getlog request: {data}")

        serial = str(data.get("sn", "")).strip()
        if (
            self.settings.expected_serial
            and serial
            and serial != self.settings.expected_serial
        ):
            raise RuntimeError(
                f"Serial mismatch: expected {self.settings.expected_serial}, "
                f"received {serial}."
            )

        return data


def make_record_id(
    serial: str,
    source_sequence: int,
    record: Dict[str, Any],
) -> str:
    """
    source_sequence is derived from the total device count.

    If the old total was 11554 and the new total is 11555, the newest row gets
    source_sequence 11555. This stays stable even though its page index shifts
    when later punches are inserted at the top.
    """
    values = [
        serial,
        str(source_sequence),
        str(record.get("enrollid", "")),
        str(record.get("time", "")),
        str(record.get("mode", "")),
        str(record.get("inout", "")),
        str(record.get("event", "")),
    ]
    return hashlib.sha256("|".join(values).encode("utf-8")).hexdigest()


def normalize(
    serial: str,
    source_sequence: int,
    record: Dict[str, Any],
) -> Dict[str, str]:
    return {
        "record_id": make_record_id(serial, source_sequence, record),
        "device_sn": serial,
        "employee_id": str(record.get("enrollid", "")).strip(),
        "employee_name": str(record.get("name", "") or "").strip(),
        "punch_timestamp": str(record.get("time", "")).strip(),
        "verify_mode": str(record.get("mode", "")).strip(),
        "inout": str(record.get("inout", "")).strip(),
        "event": str(record.get("event", "")).strip(),
    }


def chunks(
    records: List[Dict[str, str]],
    size: int,
) -> Iterable[List[Dict[str, str]]]:
    for start in range(0, len(records), size):
        yield records[start:start + size]


RAW_HEADERS = [
    "Record_ID",
    "Device_SN",
    "Employee_ID",
    "Employee_Name",
    "Punch_Timestamp",
    "Punch_Date",
    "Punch_Time",
    "Verify_Mode",
    "InOut",
    "Event",
    "Synced_At",
]


def _open_raw_sheet(settings: Settings):
    import gspread
    from google.oauth2.service_account import Credentials

    scopes = [
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive",
    ]
    creds = Credentials.from_service_account_file(
        str(settings.service_account_json), scopes=scopes
    )
    gc = gspread.authorize(creds)
    ss = gc.open_by_key(settings.spreadsheet_id)
    try:
        ws = ss.worksheet("Raw_Attendance")
    except gspread.WorksheetNotFound:
        ws = ss.add_worksheet(title="Raw_Attendance", rows=2000, cols=len(RAW_HEADERS))
        ws.append_row(RAW_HEADERS)
    if not ws.row_values(1):
        ws.append_row(RAW_HEADERS)
    return ws


def push_to_google(
    settings: Settings,
    records: List[Dict[str, str]],
) -> None:
    if settings.use_direct_sheets:
        _push_direct_sheets(settings, records)
        return

    for batch in chunks(records, settings.google_batch_size):
        response = requests.post(
            settings.apps_script_url,
            json={
                "secret": settings.ingest_secret,
                "records": batch,
            },
            timeout=60,
            allow_redirects=True,
            headers={
                "User-Agent":
                    "AiFace-Live-Google-Sheets-Connector/3.0"
            },
        )
        response.raise_for_status()

        try:
            result = response.json()
        except ValueError as exc:
            raise RuntimeError(
                "Google endpoint returned non-JSON content: "
                + response.text[:300]
            ) from exc

        if not result.get("ok"):
            raise RuntimeError(
                f"Google endpoint rejected records: {result}"
            )

        LOG.info(
            "Google accepted batch: received=%s inserted=%s duplicates=%s",
            result.get("received", len(batch)),
            result.get("inserted", 0),
            result.get("duplicates", 0),
        )


def _push_direct_sheets(
    settings: Settings,
    records: List[Dict[str, str]],
) -> None:
    from datetime import datetime, timezone, timedelta

    ist = timezone(timedelta(hours=5, minutes=30))
    synced_at = datetime.now(ist).strftime("%Y-%m-%d %H:%M:%S")

    ws = _open_raw_sheet(settings)
    existing = set()
    col = ws.col_values(1)
    for cell in col[1:]:
        if cell:
            existing.add(str(cell).strip())

    # Count existing punches per employee+day so we can assign in/out
    # Rule: 1st scan of day = in, 2nd = out, 3rd = in, ...
    day_counts: Dict[str, int] = {}
    try:
        prior = ws.get_all_records()
        for row in prior:
            pin = str(row.get("Employee_ID") or "").strip()
            day = str(row.get("Punch_Date") or str(row.get("Punch_Timestamp") or "")[:10]).strip()
            if pin and day:
                key = f"{pin}|{day}"
                day_counts[key] = day_counts.get(key, 0) + 1
    except Exception:
        LOG.exception("Could not load prior Raw_Attendance for in/out sequencing")

    rows = []
    duplicates = 0
    for r in records:
        rid = str(r.get("record_id") or "").strip()
        if not rid or rid in existing:
            duplicates += 1
            continue
        ts = str(r.get("punch_timestamp") or "").strip()
        pin = str(r.get("employee_id") or "").strip()
        day = ts[:10] if len(ts) >= 10 else ""
        key = f"{pin}|{day}"
        seq = day_counts.get(key, 0)
        punch_label = "in" if seq % 2 == 0 else "out"
        day_counts[key] = seq + 1

        rows.append([
            rid,
            str(r.get("device_sn") or ""),
            pin,
            str(r.get("employee_name") or ""),
            ts,
            day,
            ts[11:19] if len(ts) >= 19 else "",
            str(r.get("verify_mode") or ""),
            punch_label,  # ignore device inout; use first=in, second=out
            str(r.get("event") or ""),
            synced_at,
        ])
        existing.add(rid)

    for batch in chunks(
        [{"_row": row} for row in rows],
        settings.google_batch_size,
    ):
        values = [item["_row"] for item in batch]
        if values:
            ws.append_rows(values, value_input_option="USER_ENTERED")

    LOG.info(
        "Salary Box Raw_Attendance: received=%s inserted=%s duplicates=%s sheet=%s",
        len(records),
        len(rows),
        duplicates,
        settings.spreadsheet_id,
    )


def collect_newest_records(
    client: AiFaceClient,
    first_page: Dict[str, Any],
    required_count: int,
    max_pages: int,
) -> List[Dict[str, Any]]:
    """
    Collect exactly the required number of newest records.

    index 0 is newest. Subsequent indexes move farther back in history.
    """
    collected = list(first_page.get("record") or [])
    next_index = int(
        first_page.get("to", len(collected))
    )
    pages = 1

    while len(collected) < required_count and pages < max_pages:
        page = client.get_logs(next_index)
        records = list(page.get("record") or [])
        if not records:
            break

        collected.extend(records)

        new_next_index = int(
            page.get("to", next_index + len(records))
        )
        if new_next_index <= next_index:
            raise RuntimeError(
                "Device pagination did not advance while collecting "
                "newest records."
            )
        next_index = new_next_index
        pages += 1
        time.sleep(0.2)

    if len(collected) < required_count:
        raise RuntimeError(
            f"Device count increased by {required_count}, but only "
            f"{len(collected)} newest records could be retrieved. "
            "Nothing was committed; the connector will retry."
        )

    return collected[:required_count]


def sync_cycle(
    settings: Settings,
    state: State,
    client: AiFaceClient,
) -> int:
    head = client.get_logs(0)
    current_count = int(head.get("count", 0))
    previous_count = state.get_int("last_total_count")

    # First run: take a baseline and ignore every existing historical record.
    if previous_count is None:
        state.set_int("last_total_count", current_count)
        newest = (head.get("record") or [{}])[0]
        LOG.info(
            "Live baseline created at total=%d. Existing history ignored. "
            "Newest visible record: employee=%s name=%r time=%s",
            current_count,
            newest.get("enrollid", ""),
            newest.get("name", ""),
            newest.get("time", ""),
        )
        return 0

    if current_count == previous_count:
        LOG.info(
            "No new attendance records. Device total remains %d.",
            current_count,
        )
        return 0

    if current_count < previous_count:
        # Logs were cleared/rotated or the device database was replaced.
        # In live-only mode, establish a fresh baseline instead of importing
        # whatever history remains.
        LOG.warning(
            "Device total fell from %d to %d. A fresh live baseline was "
            "created; existing records were not imported.",
            previous_count,
            current_count,
        )
        state.set_int("last_total_count", current_count)
        return 0

    delta = current_count - previous_count
    raw_newest = collect_newest_records(
        client=client,
        first_page=head,
        required_count=delta,
        max_pages=settings.max_pages_per_cycle,
    )

    serial = str(
        head.get("sn") or settings.expected_serial
    ).strip()

    # Device returns newest first:
    # offset 0 has sequence current_count,
    # offset delta-1 has sequence previous_count+1.
    normalized_newest_first = [
        normalize(
            serial=serial,
            source_sequence=current_count - offset,
            record=record,
        )
        for offset, record in enumerate(raw_newest)
    ]

    # Write oldest new punch first so the Sheet stays chronological.
    normalized = list(reversed(normalized_newest_first))
    unsent = [
        record for record in normalized
        if not state.is_sent(record["record_id"])
    ]

    if unsent:
        push_to_google(settings, unsent)
        state.mark_sent(
            record["record_id"] for record in unsent
        )
        LOG.info("Wrote %s punch(es) to Raw_Attendance only (mapping runs on VPS)", len(unsent))
        # Trigger VPS mapper — never map locally
        try:
            trigger_vps_map_raw()
        except Exception:
            LOG.exception("Failed to trigger VPS Raw→attendance map")

    # Advance only after Google accepts the batch (or all were already sent).
    state.set_int("last_total_count", current_count)

    for record in normalized:
        LOG.info(
            "New punch: employee=%s name=%r time=%s",
            record["employee_id"],
            record["employee_name"],
            record["punch_timestamp"],
        )

    LOG.info(
        "Live sync complete: device total %d -> %d; detected=%d; sent=%d.",
        previous_count,
        current_count,
        delta,
        len(unsent),
    )
    return len(unsent)


def probe(settings: Settings) -> int:
    client = AiFaceClient(settings)
    data = client.get_logs(0)
    records = data.get("record") or []

    print("Connection successful")
    print(f"Device serial: {data.get('sn')}")
    print(f"Total log count: {data.get('count')}")
    print(f"Response window: {data.get('from')} -> {data.get('to')}")
    print(f"Records returned: {len(records)}")
    if records:
        first = records[0]
        print(
            "Newest visible record: "
            f"employee={first.get('enrollid')} "
            f"name={first.get('name')!r} "
            f"time={first.get('time')}"
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Sync only newly created AiFace attendance punches "
            "to Google Sheets."
        )
    )
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--once", action="store_true")
    parser.add_argument(
        "--reset-cursor",
        action="store_true",
        help=(
            "Forget the live baseline. The next run will use the "
            "current device count as a fresh baseline and import no history."
        ),
    )
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    load_dotenv()
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    try:
        settings = Settings.from_env()
    except Exception as exc:
        LOG.error("Configuration error: %s", exc)
        return 2

    if args.probe:
        try:
            return probe(settings)
        except Exception:
            LOG.exception("Probe failed.")
            return 1

    state = State(settings.state_db)
    client = AiFaceClient(settings)

    try:
        if args.reset_cursor:
            state.reset_baseline()
            LOG.info(
                "Live baseline reset. The next run will ignore all "
                "records currently on the device."
            )
            if not args.once:
                return 0

        if args.once:
            sync_cycle(settings, state, client)
            return 0

        LOG.info(
            "Continuous live sync started. Poll interval=%d seconds.",
            settings.poll_interval_seconds,
        )
        while True:
            try:
                sync_cycle(settings, state, client)
            except Exception:
                LOG.exception(
                    "Live sync cycle failed; it will retry without "
                    "advancing the saved device count."
                )
            time.sleep(settings.poll_interval_seconds)

    except KeyboardInterrupt:
        LOG.info("Stopped.")
        return 0
    except Exception:
        LOG.exception("Fatal error.")
        return 1
    finally:
        state.close()


if __name__ == "__main__":
    sys.exit(main())
