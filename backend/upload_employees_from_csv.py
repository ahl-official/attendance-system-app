"""One-off: upload employees CSV to production API."""
import csv
import json
import re
import urllib.request
import urllib.error

CSV_PATH = r"c:\Users\HP\Downloads\Employee Attendance Data - Sheet1.csv"
API_BASE = "http://103.204.169.245:8002/api"
ADMIN_PHONE = "9930068840"


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    return digits


def map_branch(dept: str) -> str:
    d = (dept or "").strip().lower()
    if "back office" in d or d == "backoffice":
        return "Back Office"
    if d in ("alchemane", "ahl", "alc", "salon") or "alchemane" in d:
        return "Salon"
    return "Salon" if d else "Back Office"


def load_rows(path: str) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        header = next(reader, None)
        for line in reader:
            if not line or not any(cell.strip() for cell in line):
                continue
            # First column may be name; handle rows with leading empty cell
            if len(line) >= 3 and line[0].strip():
                name, phone, dept = line[0].strip(), line[1].strip(), line[2].strip()
            elif len(line) >= 4 and not line[0].strip():
                name, phone, dept = line[1].strip(), line[2].strip(), line[3].strip()
            else:
                continue
            phone = normalize_phone(phone)
            if not name or len(phone) < 10:
                continue
            rows.append({
                "name": name,
                "phone": phone[-10:] if len(phone) > 10 else phone,
                "role": "employee",
                "department": "General",
                "branch": map_branch(dept),
                "designation": "Employee",
            })
    return rows


def api_post(path: str, body: dict | None = None, token: str | None = None) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body or {}).encode("utf-8")
    req = urllib.request.Request(f"{API_BASE}{path}", data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    employees = load_rows(CSV_PATH)
    print(f"Parsed {len(employees)} employees")
    salon = sum(1 for e in employees if e["branch"] == "Salon")
    bo = sum(1 for e in employees if e["branch"] == "Back Office")
    print(f"  Salon: {salon}, Back Office: {bo}")

    login = api_post("/auth/login", {"phone": ADMIN_PHONE})
    token = login["token"]
    print("Logged in as admin")

    total_created = 0
    total_skipped = []
    for i, emp in enumerate(employees, 1):
        try:
            api_post("/employees/", emp, token=token)
            total_created += 1
            if i % 10 == 0:
                print(f"  Created {i}/{len(employees)}...")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            reason = detail
            try:
                reason = json.loads(detail).get("detail", detail)
            except json.JSONDecodeError:
                pass
            total_skipped.append({"phone": emp["phone"], "name": emp["name"], "reason": reason})
            print(f"  Skip {emp['name']} ({emp['phone']}): {reason}")

    print(f"\nDone. Created: {total_created}, Skipped: {len(total_skipped)}")
    if total_skipped:
        print("Skipped:", json.dumps(total_skipped[:15], indent=2))


if __name__ == "__main__":
    main()
