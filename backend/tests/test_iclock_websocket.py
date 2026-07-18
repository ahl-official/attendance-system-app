import asyncio
import json
import importlib.util
import sys
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from fastapi import WebSocketDisconnect

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Keep this focused protocol test runnable without installing the Sheets SDK.
if importlib.util.find_spec("dotenv") is None or importlib.util.find_spec("gspread") is None:
    sheets = ModuleType("models.sheets")
    sheets.SettingsSheet = type(
        "SettingsSheet",
        (),
        {
            "get": staticmethod(lambda *args, **kwargs: ""),
            "set": staticmethod(lambda *args, **kwargs: None),
        },
    )
    sys.modules["models.sheets"] = sheets

    scanner_auto_map = ModuleType("utils.scanner_auto_map")
    scanner_auto_map.auto_map_users = lambda *args, **kwargs: {"added": 0, "total": 0}
    sys.modules["utils.scanner_auto_map"] = scanner_auto_map

    scanner_parse = ModuleType("utils.scanner_parse")
    scanner_parse.parse_attlog_body = lambda body: []
    scanner_parse.parse_user_body = lambda body: []
    scanner_parse.parse_user_line = lambda line: None
    sys.modules["utils.scanner_parse"] = scanner_parse

    scanner_user_cache = ModuleType("utils.scanner_user_cache")
    scanner_user_cache.merge_scanner_user_cache = lambda users: None
    sys.modules["utils.scanner_user_cache"] = scanner_user_cache

    adms_command_queue = ModuleType("utils.adms_command_queue")
    adms_command_queue.compose_getrequest_response = lambda sn, options: options
    sys.modules["utils.adms_command_queue"] = adms_command_queue

    raw_attendance_sheet = ModuleType("utils.raw_attendance_sheet")
    raw_attendance_sheet.append_scanner_rows = lambda *args, **kwargs: {}
    sys.modules["utils.raw_attendance_sheet"] = raw_attendance_sheet

    map_raw_attendance = ModuleType("utils.map_raw_attendance")
    map_raw_attendance.map_pending_raw_to_attendance = lambda *args, **kwargs: {}
    sys.modules["utils.map_raw_attendance"] = map_raw_attendance

from routers import iclock


class FakeWebSocket:
    def __init__(self, messages, path="/ws"):
        self.messages = [json.dumps(message) for message in messages]
        self.sent = []
        self.accepted = False
        self.closed = None
        self.client = SimpleNamespace(host="127.0.0.1")
        self.url = SimpleNamespace(path=path)

    async def accept(self):
        self.accepted = True

    async def receive_text(self):
        if not self.messages:
            raise WebSocketDisconnect()
        return self.messages.pop(0)

    async def send_json(self, payload):
        self.sent.append(payload)

    async def close(self, code=1000):
        self.closed = code


class SA120WebSocketTests(unittest.TestCase):

    def test_registration_and_sendlog(self):
        ingest_result = {
            "ok": True,
            "raw": {"inserted": 1, "duplicates": 0, "received": 1},
            "mapped": {"written": 1},
        }
        with patch.object(iclock, "_ingest_attlog", return_value=ingest_result) as ingest:
            websocket = FakeWebSocket(
                [
                    {
                        "cmd": "reg",
                        "sn": iclock.DEVICE_SN,
                        "devinfo": {"modelname": "SA-A120"},
                    },
                    {
                        "cmd": "sendlog",
                        "sn": iclock.DEVICE_SN,
                        "count": 1,
                        "logindex": 10,
                        "record": [
                            {
                                "enrollid": 4,
                                "time": "2026-07-17 14:59:25",
                                "mode": 8,
                                "inout": 0,
                                "event": 0,
                            }
                        ],
                    },
                ]
            )
            asyncio.run(iclock._handle_sa_a120_socket(websocket))

        registration, response = websocket.sent
        self.assertTrue(websocket.accepted)
        self.assertEqual(registration["ret"], "reg")
        self.assertTrue(registration["result"])
        self.assertTrue(registration["nosenduser"])
        self.assertIn("cloudtime", registration)

        self.assertEqual(
            response,
            {
                "ret": "sendlog",
                "result": True,
                "count": 1,
                "logindex": 10,
                "cloudtime": response["cloudtime"],
                "access": 1,
            },
        )
        rows, source, device_sn, map_after = ingest.call_args.args
        self.assertEqual(source, "sa-a120-websocket")
        self.assertEqual(device_sn, iclock.DEVICE_SN)
        self.assertFalse(map_after)
        self.assertEqual(
            rows,
            [
                {
                    "scanner_user_id": "4",
                    "name": "",
                    "timestamp": "2026-07-17 14:59:25",
                    "punch_type": "in",
                    "verify_mode": "8",
                    "event": "0",
                }
            ],
        )

    def test_sendlog_requires_registration(self):
        websocket = FakeWebSocket(
            [
                {
                    "cmd": "sendlog",
                    "sn": iclock.DEVICE_SN,
                    "record": [],
                }
            ],
            path="/",
        )
        asyncio.run(iclock._handle_sa_a120_socket(websocket))
        response = websocket.sent[0]

        self.assertEqual(response["ret"], "sendlog")
        self.assertFalse(response["result"])
        self.assertEqual(response["reason"], "device not registered")

    def test_unknown_serial_is_rejected(self):
        websocket = FakeWebSocket([{"cmd": "reg", "sn": "UNKNOWN"}])
        asyncio.run(iclock._handle_sa_a120_socket(websocket))
        response = websocket.sent[0]

        self.assertEqual(response["ret"], "reg")
        self.assertFalse(response["result"])
        self.assertEqual(websocket.closed, 1008)


if __name__ == "__main__":
    unittest.main()
