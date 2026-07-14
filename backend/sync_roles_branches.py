"""Sync employee branch + role from CSV against production."""
import csv
import json
import re
import urllib.request
import urllib.error

CSV_PATH = r"c:\Users\HP\Downloads\Employee Attendance Data - Sheet1.csv"
API_BASE = "http://103.204.169.245:8002/api"
ADMIN_PHONE = "9930068840"

# Phones that should keep admin access
ADMIN_PHONES = {
    "9930068840",  # Amit
    "7021247525",  # Aman
}


def normalize_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    return digits[-10:] if len(digits) >= 10 else digits


def map_branch(dept: str) -> str:
    d = (dept or "").strip().lower()
    if "back office" in d or d == "backoffice":
        return "Back Office"
    return "Salon"


def load_csv_map(path: str) -> dict[str, str]:
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        next(reader, None)
        for line in reader:
            if not line or not any(cell.strip() for cell in line):
                continue
            if line[0].strip():
                name, phone, dept = line[0].strip(), line[1].strip(), line[2].strip()
            elif len(line) >= 4:
                name, phone, dept = line[1].strip(), line[2].strip(), line[3].strip()
            else:
                continue
            phone = normalize_phone(phone)
            if phone:
                out[phone] = map_branch(dept)
    return out


def api(method: str, path: str, body=None, token=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(f"{API_BASE}{path}", data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main():
    csv_map = load_csv_map(CSV_PATH)
    login = api("POST", "/auth/login", {"phone": ADMIN_PHONE})
    token = login["token"]
    employees = api("GET", "/employees/", token=token)

    branch_fixed = 0
    role_fixed = 0
    already_ok = 0

    for emp in employees:
        phone = normalize_phone(emp.get("phone", ""))
        emp_id = emp["id"]
        current_branch = (emp.get("branch") or emp.get("branch_name") or "").strip()
        current_role = (emp.get("role") or "employee").strip().lower()

        updates = {}

        if phone in csv_map:
            want_branch = csv_map[phone]
            designation = (emp.get("designation") or "").strip().lower()
            is_administrator = "administrator" in designation
            want_role = "admin" if is_administrator else "employee"
            if current_branch != want_branch:
                updates["branch"] = want_branch
            if current_role != want_role:
                updates["role"] = want_role
        elif phone in ADMIN_PHONES or current_role == "admin":
            want_role = "admin"
            if current_role != want_role:
                updates["role"] = want_role
            ADMIN_PHONES.add(phone)
        else:
            designation = (emp.get("designation") or "").strip().lower()
            if "administrator" in designation and current_role != "admin":
                updates["role"] = "admin"

        if not updates:
            already_ok += 1
            continue

        try:
            api("PUT", f"/employees/{emp_id}", updates, token=token)
            if "branch" in updates:
                branch_fixed += 1
                print(f"Branch: {emp['name']} ({phone}) -> {updates['branch']}")
            if "role" in updates:
                role_fixed += 1
                print(f"Role: {emp['name']} ({phone}) -> {updates['role']}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            print(f"FAIL {emp['name']} ({phone}): {detail}")

    print(f"\nSummary: {already_ok} already correct, {branch_fixed} branch updates, {role_fixed} role updates")
    print(f"Admins ({len(ADMIN_PHONES)}): {sorted(ADMIN_PHONES)}")

    # Verify counts
    employees = api("GET", "/employees/", token=token)
    salon = sum(1 for e in employees if (e.get("branch") or "") == "Salon")
    bo = sum(1 for e in employees if (e.get("branch") or "") == "Back Office")
    admins = [e for e in employees if (e.get("role") or "") == "admin"]
    print(f"Total {len(employees)} | Salon {salon} | Back Office {bo} | Admins {len(admins)}")
    for a in admins:
        print(f"  admin: {a['name']} ({a['phone']}) branch={a.get('branch')}")


if __name__ == "__main__":
    main()
