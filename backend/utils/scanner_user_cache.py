"""Cache scanner PIN → name from device USER sync; used during automated punch mapping."""

import json

from models.sheets import SettingsSheet


def load_scanner_user_cache() -> dict[str, str]:
    raw = SettingsSheet.get_all().get("scanner_users_cache", "{}")
    try:
        data = json.loads(raw) if isinstance(raw, str) else {}
        return {str(k): str(v) for k, v in data.items()}
    except json.JSONDecodeError:
        return {}


def merge_scanner_user_cache(users: list[dict]) -> int:
    cache = load_scanner_user_cache()
    added = 0
    for u in users:
        pin = str(u.get("scanner_user_id") or "").strip()
        name = (u.get("name") or "").strip()
        if pin and name and cache.get(pin) != name:
            cache[pin] = name
            added += 1
    if added:
        SettingsSheet.set("scanner_users_cache", json.dumps(cache))
    return added


def name_for_pin(pin: str) -> str:
    return load_scanner_user_cache().get(str(pin).strip(), "")
