"""Seed late_monthly_allowance from Employee Attendance Data PDF phones.

Seniors with 10: Anita Lakra, Bunno, Daisy Swami.
Everyone else matched by phone gets 6. Unmatched app employees stay default 6.

Uses a single sheet read + batch cell updates to stay under Sheets quota.
"""
from __future__ import annotations

import time

# phone -> late allowance (from PDF)
PDF_LATE_ALLOWANCE = {
    "9967947422": 6,
    "8369024665": 6,
    "7021247525": 6,
    "9930068840": 6,
    "9869771157": 6,
    "6296786361": 10,
    "8112427535": 6,
    "8108773768": 6,
    "9372804775": 6,
    "9167472089": 6,
    "9373351637": 6,
    "9326642012": 6,
    "7450821315": 6,
    "9372662168": 6,
    "7388934675": 6,
    "9619122558": 10,
    "7063112885": 6,
    "6009503566": 6,
    "9765880333": 10,
    "9987921288": 6,
    "9619885504": 6,
    "9833004682": 6,
    "9833076894": 6,
    "7718066732": 6,
    "9152069978": 6,
    "9167741421": 6,
    "7045187519": 6,
    "8779403012": 6,
    "7349730479": 6,
    "8693874370": 6,
    "8451968280": 6,
    "7565050081": 6,
    "7400315354": 6,
    "7710083477": 6,
    "9920975602": 6,
    "8928684421": 6,
    "9867737202": 6,
    "7506124355": 6,
    "9137595457": 6,
    "9233429254": 6,
    "9058696524": 6,
    "8808888475": 6,
    "7065487786": 6,
    "7715818611": 6,
    "9105725871": 6,
    "9819488267": 6,
    "9561967349": 6,
    "9137283588": 6,
    "9769735325": 6,
    "9920047141": 6,
    "7073060589": 6,
    "9326557410": 6,
    "8655037478": 6,
    "6363474992": 6,
    "9820498692": 6,
    "8104725640": 6,
    "7304195230": 6,
    "9769015860": 6,
    "7506814891": 6,
    "8108034202": 6,
    "9152555413": 6,
    "7256844066": 6,
    "9339831693": 6,
    "9833477663": 6,
    "7045841238": 6,
    "9307052427": 6,
    "9987338962": 6,
    "7972758287": 6,
    "7337687684": 6,
    "9907478688": 6,
    "9082243023": 6,
    "9372965381": 6,
    "8422015716": 6,
    "9082651771": 6,
    "7679258277": 6,
    "8369626183": 6,
    "8451057706": 6,
    "8108502606": 6,
    "8308695986": 6,
    "9769141897": 6,
    "9362098201": 6,
    "9372083146": 6,
    "7058041501": 6,
    "8355824699": 6,
    "9920452510": 6,
    "9604014875": 6,
    "8286565518": 6,
    "8657362540": 6,
}


def seed_late_allowances() -> dict:
    """Batch-write late_monthly_allowance for PDF-matched phones."""
    from models.sheets import get_sheet, _invalidate_sheet_cache

    ws = get_sheet("employees")
    headers = ws.row_values(1)
    if "late_monthly_allowance" not in headers or "phone" not in headers:
        return {"updated": 0, "error": "missing columns — run init_sheets first"}

    phone_col = headers.index("phone")
    late_col = headers.index("late_monthly_allowance")
    name_col = headers.index("name") if "name" in headers else None

    values = ws.get_all_values()
    updates = []
    skipped = 0
    already = 0

    for row_idx, row in enumerate(values[1:], start=2):
        phone = str(row[phone_col] if phone_col < len(row) else "").strip()
        if phone not in PDF_LATE_ALLOWANCE:
            skipped += 1
            continue
        allowance = str(PDF_LATE_ALLOWANCE[phone])
        current = str(row[late_col] if late_col < len(row) else "").strip()
        if current == allowance:
            already += 1
            continue
        col_letter = _col_letter(late_col + 1)
        name = row[name_col] if name_col is not None and name_col < len(row) else phone
        updates.append((f"{col_letter}{row_idx}", allowance, name))

    written = 0
    for i in range(0, len(updates), 40):
        chunk = updates[i : i + 40]
        body = [{"range": cell, "values": [[val]]} for cell, val, _ in chunk]
        if body:
            ws.batch_update(body)
            written += len(chunk)
            for _, val, name in chunk:
                print(f"updated {name} -> {val}")
        if i + 40 < len(updates):
            time.sleep(3)

    _invalidate_sheet_cache("employees")
    return {
        "updated": written,
        "already_ok": already,
        "skipped_no_pdf_match": skipped,
        "pdf_rows": len(PDF_LATE_ALLOWANCE),
    }


def _col_letter(n: int) -> str:
    letters = ""
    while n:
        n, rem = divmod(n - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


if __name__ == "__main__":
    import os
    import sys
    from pathlib import Path

    backend = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(backend))
    os.chdir(backend)
    from models.sheets import init_sheets

    init_sheets()
    print(seed_late_allowances())
