/**
 * AiFace attendance receiver for Google Sheets.
 *
 * Setup:
 * 1. Create/open a Google Sheet.
 * 2. Extensions -> Apps Script.
 * 3. Paste this code.
 * 4. Project Settings -> Script properties:
 *      INGEST_SECRET = a long private random value
 * 5. Deploy -> New deployment -> Web app
 *      Execute as: Me
 *      Access: the least-public option that still allows the office connector
 * 6. Copy the deployment URL ending in /exec.
 */

const CONFIG = Object.freeze({
  SHEET_NAME: 'Raw_Attendance',
  SECRET_PROPERTY: 'INGEST_SECRET',
  HEADERS: [
    'Record_ID',
    'Device_SN',
    'Employee_ID',
    'Employee_Name',
    'Punch_Timestamp',
    'Punch_Date',
    'Punch_Time',
    'Verify_Mode',
    'InOut',
    'Event',
    'Synced_At'
  ]
});

function doGet() {
  return json_({
    ok: true,
    service: 'aiface-web-api-attendance',
    message: 'Endpoint is running. Attendance records must be sent using POST.'
  });
}

function doPost(e) {
  let lock;
  try {
    const body = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    const expected = PropertiesService.getScriptProperties()
      .getProperty(CONFIG.SECRET_PROPERTY);

    if (!expected) {
      return json_({ok: false, error: 'INGEST_SECRET is not configured.'});
    }

    if (String(body.secret || '') !== String(expected)) {
      return json_({ok: false, error: 'Unauthorized.'});
    }

    const records = Array.isArray(body.records) ? body.records : [];
    if (records.length === 0) {
      return json_({ok: true, inserted: 0, duplicates: 0});
    }
    if (records.length > 1000) {
      return json_({ok: false, error: 'Maximum 1000 records per request.'});
    }

    lock = LockService.getScriptLock();
    lock.waitLock(30000);

    const ss = SpreadsheetApp.getActiveSpreadsheet();
    let sheet = ss.getSheetByName(CONFIG.SHEET_NAME);
    if (!sheet) sheet = ss.insertSheet(CONFIG.SHEET_NAME);

    ensureHeaders_(sheet);

    const existing = new Set();
    const lastRow = sheet.getLastRow();
    if (lastRow >= 2) {
      const values = sheet.getRange(2, 1, lastRow - 1, 1).getDisplayValues();
      values.forEach(r => {
        const id = String(r[0] || '').trim();
        if (id) existing.add(id);
      });
    }

    const receivedAt = Utilities.formatDate(
      new Date(),
      Session.getScriptTimeZone() || 'Asia/Kolkata',
      'yyyy-MM-dd HH:mm:ss'
    );

    const rows = [];
    let duplicates = 0;

    records.forEach(r => {
      const id = String(r.record_id || '').trim();
      if (!id || existing.has(id)) {
        duplicates++;
        return;
      }

      const timestamp = String(r.punch_timestamp || '').trim();
      rows.push([
        safe_(id),
        safe_(r.device_sn),
        safe_(r.employee_id),
        safe_(r.employee_name),
        safe_(timestamp),
        safe_(timestamp.slice(0, 10)),
        safe_(timestamp.slice(11, 19)),
        safe_(r.verify_mode),
        safe_(r.inout),
        safe_(r.event),
        safe_(receivedAt)
      ]);
      existing.add(id);
    });

    if (rows.length) {
      sheet.getRange(
        sheet.getLastRow() + 1,
        1,
        rows.length,
        CONFIG.HEADERS.length
      ).setValues(rows);
    }

    return json_({
      ok: true,
      received: records.length,
      inserted: rows.length,
      duplicates: duplicates
    });
  } catch (err) {
    return json_({
      ok: false,
      error: err && err.message ? err.message : String(err)
    });
  } finally {
    if (lock) {
      try { lock.releaseLock(); } catch (_) {}
    }
  }
}

function ensureHeaders_(sheet) {
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, CONFIG.HEADERS.length)
      .setValues([CONFIG.HEADERS]);
    sheet.setFrozenRows(1);
    return;
  }

  const current = sheet.getRange(1, 1, 1, CONFIG.HEADERS.length)
    .getDisplayValues()[0];

  const mismatch = CONFIG.HEADERS.some((h, i) => current[i] !== h);
  if (mismatch) {
    throw new Error(
      'Raw_Attendance already exists but its headers do not match.'
    );
  }
}

function safe_(value) {
  const text = value === null || value === undefined ? '' : String(value);
  return /^[=+\-@]/.test(text) ? "'" + text : text;
}

function json_(value) {
  return ContentService
    .createTextOutput(JSON.stringify(value))
    .setMimeType(ContentService.MimeType.JSON);
}
