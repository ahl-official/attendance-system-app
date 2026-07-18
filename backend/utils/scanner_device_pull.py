"""
VPS-side AiFace HTTP pull → Raw_Attendance → monthly attendance.

Runs on the VPS (systemd) and polls the device getlog API every N seconds.
No human or laptop bridge required once the device is reachable from the VPS
(direct IP + port-forward, or AIFACE_BASE_URL cloud tunnel).

Usage:
  python -m utils.scanner_device_pull --once
  python -m utils.scanner_device_pull --loop
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

LOG = logging.getLogger("scanner_device_pull")
IST = timezone(timedelta(hours=5, minutes=30))
DEFAULT_STATE = Path("/var/lib/salarybox/scanner_pull_state.db")


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if not raw or not str(raw).strip():
        return default
    return int(raw)


@dataclass(frozen=True)
class PullSettings:
    device_ip: str
    device_password: str
    expected_serial: str
    device_port: int
    device_base_url: str
    request_timeout: int
    poll_interval_seconds: int
    max_pages_per_cycle: int
    state_db: Path

    @property
    def device_api_url(self) -> str:
        base = (self.device_base_url or "").strip().rstrip("/")
        if base:
            return f"{base}/api"
        if self.device_port == 80:
            return f"http://{self.device_ip}/api"
        return f"http://{self.device_ip}:{self.device_port}/api"

    @classmethod
    def from_env(cls) -> "PullSettings":
        return cls(
            device_ip=os.getenv("AIFACE_IP", "192.168.5.229").strip(),
            device_password=os.getenv("AIFACE_WEB_PASSWORD", "123").strip(),
            expected_serial=os.getenv("AIFACE_SN", "AYTD26044332").strip(),
            device_port=_env_int("AIFACE_PORT", 80),
            device_base_url=os.getenv("AIFACE_BASE_URL", "").strip(),
            request_timeout=_env_int("REQUEST_TIMEOUT_SECONDS", 25),
            poll_interval_seconds=max(15, _env_int("POLL_INTERVAL_SECONDS", 30)),
            max_pages_per_cycle=max(1, _env_int("MAX_PAGES_PER_CYCLE", 20)),
            state_db=Path(
                os.getenv("SCANNER_PULL_STATE_DB", str(DEFAULT_STATE))
            ).resolve(),
        )


class PullState:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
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

    def close(self) -> None:
        self.db.close()


class AiFacePullClient:
    def __init__(self, settings: PullSettings) -> None:
        self.settings = settings
        self.session = requests.Session()
        host = settings.device_ip or "device"
        self.session.headers.update({
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Content-Type": "application/json",
            "Origin": f"http://{host}",
            "Referer": f"http://{host}/logview.html",
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": "SalaryBox-VPS-Scanner-Pull/1.0",
        })
        if settings.device_ip:
            for name, val in (("lang", "English"), ("pwd", settings.device_password), ("deviceid", "1")):
                self.session.cookies.set(name, val, domain=settings.device_ip, path="/")

    def get_logs(self, index: int) -> dict[str, Any]:
        resp = self.session.post(
            self.settings.device_api_url,
            json={
                "password": self.settings.device_password,
                "cmd": "getlog",
                "index": int(index),
            },
            timeout=self.settings.request_timeout,
        )
        resp.raise_for_status()
        data = resp.json()
        if data.get("result") is not True or data.get("ret") != "getlog":
            raise RuntimeError(f"Device rejected getlog: {data}")
        serial = str(data.get("sn", "")).strip()
        if (
            self.settings.expected_serial
            and serial
            and serial != self.settings.expected_serial
        ):
            raise RuntimeError(
                f"Serial mismatch: expected {self.settings.expected_serial}, got {serial}"
            )
        return data


def _collect_newest(
    client: AiFacePullClient,
    first_page: dict[str, Any],
    required: int,
    max_pages: int,
) -> list[dict[str, Any]]:
    collected = list(first_page.get("record") or [])
    next_index = int(first_page.get("to", len(collected)))
    pages = 1
    while len(collected) < required and pages < max_pages:
        page = client.get_logs(next_index)
        records = list(page.get("record") or [])
        if not records:
            break
        collected.extend(records)
        new_next = int(page.get("to", next_index + len(records)))
        if new_next <= next_index:
            raise RuntimeError("Device pagination stalled while collecting newest records")
        next_index = new_next
        pages += 1
        time.sleep(0.15)
    if len(collected) < required:
        raise RuntimeError(
            f"Count increased by {required} but only retrieved {len(collected)} records"
        )
    return collected[:required]


def _to_ingest_rows(
    serial: str,
    current_count: int,
    raw_records: list[dict[str, Any]],
) -> list[dict]:
    rows = []
    for offset, record in enumerate(raw_records):
        rows.append({
            "scanner_user_id": str(record.get("enrollid", "")).strip(),
            "name": str(record.get("name") or "").strip(),
            "timestamp": str(record.get("time", "")).strip(),
            "verify_mode": str(record.get("mode", "")).strip(),
            "event": str(record.get("event", "")).strip(),
            "_seq": current_count - offset,
            "_sn": serial,
        })
    return list(reversed(rows))


_last_unreachable_log = 0.0


def _log_pull_event(kind: str, detail: str, extra: dict | None = None) -> None:
    global _last_unreachable_log
    if kind == "pull_unreachable":
        now = time.time()
        if now - _last_unreachable_log < 600:
            return
        _last_unreachable_log = now
    try:
        from models.sheets import SettingsSheet

        payload = {
            "at": datetime.now(IST).isoformat(),
            "kind": kind,
            "detail": detail[:500],
            "source": "vps-pull",
        }
        if extra:
            payload.update(extra)
        SettingsSheet.set("last_scanner_device_event", json.dumps(payload))
        if kind == "pull_ok":
            SettingsSheet.set("last_scanner_sync", datetime.now(IST).isoformat())
    except Exception:
        pass


def pull_once(settings: PullSettings | None = None) -> dict:
    """One pull cycle. Returns summary dict."""
    settings = settings or PullSettings.from_env()
    state = PullState(settings.state_db)
    client = AiFacePullClient(settings)

    try:
        head = client.get_logs(0)
        current_count = int(head.get("count", 0))
        previous_count = state.get_int("last_total_count")

        if previous_count is None:
            state.set_int("last_total_count", current_count)
            LOG.info("Baseline set at device count=%s (history ignored)", current_count)
            _log_pull_event("pull_baseline", f"count={current_count}")
            return {"inserted": 0, "mapped": 0, "baseline": current_count}

        if current_count == previous_count:
            LOG.debug("No new punches (count=%s)", current_count)
            return {"inserted": 0, "mapped": 0, "count": current_count}

        if current_count < previous_count:
            LOG.warning("Device count dropped %s→%s; resetting baseline", previous_count, current_count)
            state.set_int("last_total_count", current_count)
            return {"inserted": 0, "mapped": 0, "reset": True}

        delta = current_count - previous_count
        raw_newest = _collect_newest(
            client, head, delta, settings.max_pages_per_cycle
        )
        serial = str(head.get("sn") or settings.expected_serial).strip()
        ingest_rows = _to_ingest_rows(serial, current_count, raw_newest)

        from utils.raw_attendance_sheet import append_scanner_rows
        from utils.map_raw_attendance import map_pending_raw_to_attendance

        raw_result = append_scanner_rows(ingest_rows, device_sn=serial)
        mapped = map_pending_raw_to_attendance(limit=300, fresh_raw=True)

        state.set_int("last_total_count", current_count)
        summary = {
            "inserted": raw_result.get("inserted", 0),
            "duplicates": raw_result.get("duplicates", 0),
            "mapped_written": mapped.get("written", 0),
            "count": current_count,
            "delta": delta,
        }
        LOG.info(
            "Pull OK: delta=%s raw_inserted=%s mapped=%s",
            delta,
            summary["inserted"],
            summary["mapped_written"],
        )
        _log_pull_event(
            "pull_ok",
            f"raw +{summary['inserted']} mapped +{summary['mapped_written']}",
            summary,
        )
        return summary
    except requests.RequestException as exc:
        LOG.warning("Device unreachable from VPS (%s): %s", settings.device_api_url, exc)
        _log_pull_event("pull_unreachable", str(exc)[:300])
        return {"inserted": 0, "mapped": 0, "error": "unreachable"}
    except Exception as exc:
        LOG.exception("Pull cycle failed")
        _log_pull_event("pull_error", str(exc)[:300])
        raise
    finally:
        state.close()


def maybe_sync_users(settings: PullSettings, state: PullState | None = None) -> dict:
    """Run getuserlist → stub employees at most once per USER_SYNC_INTERVAL_SECONDS."""
    interval = max(300, _env_int("USER_SYNC_INTERVAL_SECONDS", 3600))
    own_state = state is None
    state = state or PullState(settings.state_db)
    try:
        last = state.get_int("last_user_sync_epoch") or 0
        now = int(time.time())
        if last and now - last < interval:
            return {"skipped": True, "next_in": interval - (now - last)}
        from utils.scanner_user_sync import sync_users_from_scanner

        result = sync_users_from_scanner(branch="Salon", create_missing=True)
        state.set_int("last_user_sync_epoch", now)
        _log_pull_event(
            "user_sync",
            f"created={result.get('created_stubs', 0)} mapped={result.get('mapped_existing', 0)}",
            result,
        )
        return result
    except Exception as exc:
        LOG.warning("User sync failed: %s", exc)
        _log_pull_event("user_sync_error", str(exc)[:300])
        return {"error": str(exc)[:200]}
    finally:
        if own_state:
            state.close()


def probe(settings: PullSettings | None = None) -> int:
    settings = settings or PullSettings.from_env()
    client = AiFacePullClient(settings)
    data = client.get_logs(0)
    print("OK", settings.device_api_url)
    print("serial", data.get("sn"))
    print("count", data.get("count"))
    rec = (data.get("record") or [{}])[0]
    if rec:
        print(
            "newest",
            rec.get("enrollid"),
            rec.get("name"),
            rec.get("time"),
        )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="VPS AiFace attendance pull")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--sync-users", action="store_true", help="Pull scanner user list into employees")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )

    # Allow `python -m utils.scanner_device_pull` from backend dir.
    backend = Path(__file__).resolve().parents[1]
    if str(backend) not in sys.path:
        sys.path.insert(0, str(backend))
    os.chdir(backend)

    env_file = os.getenv("SCANNER_PULL_ENV", "/opt/salary-box-app/scanner-pull.env")
    # Prefer aiface-sync env when present
    for candidate in (
        env_file,
        "/opt/salary-box-aiface-sync/.env",
    ):
        if Path(candidate).is_file():
            for line in Path(candidate).read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())

    settings = PullSettings.from_env()

    if args.probe:
        return probe(settings)

    if args.sync_users:
        from utils.scanner_user_sync import sync_users_from_scanner

        result = sync_users_from_scanner(branch="Salon", create_missing=True)
        print(json.dumps(result, indent=2))
        return 0

    if args.loop:
        LOG.info(
            "VPS scanner pull loop started (every %ss, url=%s)",
            settings.poll_interval_seconds,
            settings.device_api_url,
        )
        # Sync users once at startup, then on interval inside maybe_sync_users
        try:
            maybe_sync_users(settings)
        except Exception:
            LOG.exception("Initial user sync failed")
        while True:
            try:
                pull_once(settings)
            except Exception:
                LOG.exception("Pull failed; retrying")
            try:
                maybe_sync_users(settings)
            except Exception:
                LOG.exception("User sync failed; continuing")
            time.sleep(settings.poll_interval_seconds)
        return 0

    pull_once(settings)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
