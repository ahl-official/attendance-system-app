"""Match WhatsApp name/department to Salary Box employees."""
from __future__ import annotations

import re
from typing import Optional


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def match_employee(employees: list[dict], name: str, department: str = "") -> Optional[dict]:
    """Best-effort match: exact → first-name → contains → startswith."""
    q = _norm(name)
    if not q:
        return None
    dept_q = _norm(department)

    scored: list[tuple[int, dict]] = []
    for emp in employees:
        en = _norm(str(emp.get("name") or ""))
        if not en:
            continue
        score = 0
        if en == q:
            score = 100
        elif en.startswith(q + " ") or en.split()[0] == q:
            score = 80
        elif q in en or en in q:
            score = 60
        else:
            # token overlap
            qt = set(q.split())
            et = set(en.split())
            if qt and qt.issubset(et):
                score = 70
            elif qt & et:
                score = 40
        if score <= 0:
            continue
        if dept_q:
            ed = _norm(str(emp.get("department") or emp.get("department_name") or ""))
            eb = _norm(str(emp.get("branch") or emp.get("branch_name") or ""))
            if dept_q in ed or dept_q in eb or ed in dept_q or eb in dept_q:
                score += 15
        scored.append((score, emp))

    if not scored:
        return None
    scored.sort(key=lambda x: (-x[0], str(x[1].get("name") or "")))
    best_score, best = scored[0]
    # Ambiguous if top two are close and not exact
    if len(scored) > 1 and best_score < 100 and scored[1][0] >= best_score - 5:
        return None
    if best_score < 40:
        return None
    return best
