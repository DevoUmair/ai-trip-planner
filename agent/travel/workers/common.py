"""Shared worker helpers."""
from security.injection import sanitize_untrusted


def feedback_for(state: dict, key: str) -> str:
    return sanitize_untrusted((state.get("feedback") or {}).get(key, ""), 300)
