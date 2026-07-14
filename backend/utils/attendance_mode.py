"""How attendance is captured per branch: mobile GPS or face scanner."""


def get_attendance_mode(branch_or_settings: dict) -> str:
    """Return 'scanner' or 'mobile'. Salon defaults to scanner."""
    if not branch_or_settings:
        return "mobile"
    mode = str(branch_or_settings.get("attendance_mode", "")).strip().lower()
    if mode in ("mobile", "scanner"):
        return mode
    name = (
        branch_or_settings.get("branch_name")
        or branch_or_settings.get("name")
        or branch_or_settings.get("branch")
        or ""
    )
    if str(name).strip().lower() == "salon":
        return "scanner"
    return "mobile"
