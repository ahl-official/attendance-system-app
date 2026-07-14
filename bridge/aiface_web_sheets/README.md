# AiFace Local Web API → Google Sheets

This package is tailored to the confirmed device response:

```json
{
  "ret": "getlog",
  "sn": "AYTD26044332",
  "result": true,
  "count": 11547,
  "from": 11475,
  "to": 11525,
  "record": [
    {
      "enrollid": 373848,
      "name": "Example",
      "time": "2025-07-24 11:25:20",
      "mode": 8,
      "inout": 0,
      "event": 0
    }
  ]
}
```

The connector uses only this read request:

```text
POST http://192.168.5.219/api
{"password":"...","cmd":"getlog","index":N}
```

It does not delete logs, modify users, copy biometric templates, change network
settings, or change the existing Yunatt server.

## 1. Change the exposed password

The Embedded Webserver password appeared in screenshots/request details.
After testing, change it on the device and put the new value only in `.env`.

## 2. Create the Google endpoint

1. Create/open a Google Sheet.
2. Extensions → Apps Script.
3. Paste `apps_script.gs`.
4. Apps Script Project Settings → Script properties.
5. Add:
   - Name: `INGEST_SECRET`
   - Value: a long random secret
6. Set the project timezone to Asia/Kolkata.
7. Deploy → New deployment → Web app.
8. Execute as: Me.
9. Select the least-public access option that still permits the office PC.
10. Copy the `/exec` URL.

## 3. Install

1. Extract this folder on the Lenovo laptop that can reach `192.168.5.219`.
2. Install Python 3.11 or newer.
3. Run `setup_windows.bat`.
4. Open `.env` in Notepad.
5. Fill:
   - `AIFACE_WEB_PASSWORD`
   - `APPS_SCRIPT_URL`
   - `INGEST_SECRET`

## 4. Choose the first import

In `.env`:

```text
INITIAL_SYNC_MODE=recent
INITIAL_LOOKBACK_RECORDS=1000
```

Options:

- `recent`: import the latest N records, then continue automatically.
- `all`: import all historical records.
- `new_only`: import only punches created after setup.

For the safest first test, keep `recent` and set the lookback to `100`.

## 5. Probe

Run `probe_device.bat`.

Expected output:

```text
Connection successful
Device serial: AYTD26044332
Total log count: ...
Response window: 0 -> 50
Records returned: 50
```

## 6. Test one sync

Run `sync_once.bat`.

Open the Google Sheet. A tab named `Raw_Attendance` will be created.

Columns:

- Record ID
- Device serial
- Employee ID
- Employee name
- Punch timestamp/date/time
- Verify mode
- InOut
- Event
- Synced time

## 7. Run continuously

Run `run_forever.bat`.

For permanent use, configure Windows Task Scheduler to start
`run_forever.bat` when the computer starts.

## Duplicate protection

Each record gets a SHA-256 ID based on:

- Device serial
- Employee ID
- Punch time
- Verify mode
- InOut
- Event

Duplicates are blocked both locally and inside Google Sheets.

## Large history

The confirmed firmware returned 50 records per request. The connector limits
each cycle to `MAX_PAGES_PER_CYCLE` to avoid overloading the attendance terminal.
A full 11,000+ record import will therefore finish across multiple cycles.

## Important files

- `.env`: secrets and configuration; keep private
- `aiface_web_state.db`: cursor and duplicate state; do not delete normally
- `apps_script.gs`: Google Sheet receiver
- `aiface_web_to_sheets.py`: local connector

## Recovery

If the source cursor needs to be recalculated, run `reset_cursor.bat`.
This keeps duplicate hashes, so existing Sheet rows should not be reinserted.

Never use the web page's **Delete all Log** option.
