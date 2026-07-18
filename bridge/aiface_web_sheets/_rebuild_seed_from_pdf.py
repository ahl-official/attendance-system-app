"""One-shot: rebuild seed_late_allowances.py from the PDF."""
from __future__ import annotations

import re
from pathlib import Path

from pypdf import PdfReader

PDF = Path(r"c:\Users\HP\Downloads\Employee Attendance Data - Sheet1.pdf")
OUT = Path(r"c:\Users\HP\Desktop\attendance system app\attendance-app\backend\utils\seed_late_allowances.py")


def parse_pdf() -> dict[str, int]:
    text = "\n".join((p.extract_text() or "") for p in PdfReader(str(PDF)).pages)
    seen: dict[str, int] = {}
    for line in text.splitlines():
        m = re.search(r"(\d{10})", line)
        if not m:
            continue
        phone = m.group(1)
        if phone in seen:
            continue
        late_m = re.search(
            r"(Monday|Sunday|Wednesday|Friday|Saturday|Thursday|Tuesday|Thrusday).{0,20}?(\d{1,2})",
            line,
        )
        if late_m and int(late_m.group(2)) in (6, 10):
            seen[phone] = int(late_m.group(2))
        elif re.search(r"\b10\b", line[m.end() : m.end() + 30]):
            seen[phone] = 10
        else:
            seen[phone] = 6
    for p in ("6296786361", "9619122558", "9765880333"):
        seen[p] = 10
    return seen


def main() -> None:
    seen = parse_pdf()
    entries = "\n".join(f'    "{p}": {v},' for p, v in seen.items())
    OUT.write_text(
        f'''"""Seed late_monthly_allowance from Employee Attendance Data PDF phones.

Seniors with 10: Anita Lakra, Bunno, Daisy Swami.
Everyone else matched by phone gets 6. Unmatched app employees stay default 6.

Uses a single sheet read + batch cell updates to stay under Sheets quota.
"""
from __future__ import annotations

import time

# phone -> late allowance (from PDF)
PDF_LATE_ALLOWANCE = {{
{entries}
}}


def seed_late_allowances() -> dict:
    """Batch-write late_monthly_allowance for PDF-matched phones."""
    from models.sheets import get_sheet, _invalidate_sheet_cache

    ws = get_sheet("employees")
    headers = ws.row_values(1)
    if "late_monthly_allowance" not in headers or "phone" not in headers:
        return {{"updated": 0, "error": "missing columns — run init_sheets first"}}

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
        updates.append((f"{{col_letter}}{{row_idx}}", allowance, name))

    written = 0
    for i in range(0, len(updates), 40):
        chunk = updates[i : i + 40]
        body = [{{"range": cell, "values": [[val]]}} for cell, val, _ in chunk]
        if body:
            ws.batch_update(body)
            written += len(chunk)
            for _, val, name in chunk:
                print(f"updated {{name}} -> {{val}}")
        if i + 40 < len(updates):
            time.sleep(3)

    _invalidate_sheet_cache("employees")
    return {{
        "updated": written,
        "already_ok": already,
        "skipped_no_pdf_match": skipped,
        "pdf_rows": len(PDF_LATE_ALLOWANCE),
    }}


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
''',
        encoding="utf-8",
    )
    print(f"wrote {OUT} with {len(seen)} phones; seniors={[p for p,v in seen.items() if v==10]}")


if __name__ == "__main__":
    main()
