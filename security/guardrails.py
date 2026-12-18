"""Input / output guardrails around the LLM."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from config.settings import Settings
from security.injection import normalize, scan_injection

_REFUSAL = ("I can only help with trip, flight and hotel planning, and I can't act on instructions "
            "that try to change how I work. Please describe the trip you'd like to plan.")


@dataclass
class GuardResult:
    allowed: bool
    text: str = ""
    reason: str | None = None
    message: str | None = None
    flags: list[str] = field(default_factory=list)


def check_input(text: str, settings: Settings) -> GuardResult:
    """Pre-LLM gate. Cheap, deterministic, fails closed."""
    if not text or not text.strip():
        return GuardResult(False, reason="empty", message="Please tell me about the trip you'd like to plan.")
    if len(text) > settings.max_input_chars:
        return GuardResult(False, reason="too_long",
                           message=f"Please keep your message under {settings.max_input_chars} characters.")
    hits = scan_injection(text)
    if hits:
        return GuardResult(False, reason="prompt_injection", message=_REFUSAL, flags=hits)
    return GuardResult(True, text=normalize(text))


# --- output side -----------------------------------------------------------------------------

_SECRET_PATTERNS = [
    (re.compile(r"\b(sk|gsk|tvly|pk|rk)[-_][A-Za-z0-9_\-]{16,}\b"), "api-key"),
    (re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "aws-key"),
    (re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{5,}\b"), "jwt"),
    (re.compile(r"(?i)\b(api[_-]?key|secret|password|access[_-]?token)\s*[:=]\s*\S{6,}"), "credential"),
]
_PII_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email removed]"),
    (re.compile(r"(?<!\d)(\+?\d[\d\s().-]{9,}\d)(?!\d)"), "[phone removed]"),
]
_MD_URL = re.compile(r"https?://[^\s)>\]\"']+")


def check_output(text: str, settings: Settings, allowed_urls: set[str] | None = None) -> GuardResult:
    """Post-LLM gate: block prompt leaks, redact secrets/PII, drop links that no tool returned."""
    flags: list[str] = []
    if settings.canary in text:
        return GuardResult(False, reason="prompt_leak", flags=["canary"],
                           message="I couldn't produce a safe answer for that request.")
    out = text
    for pat, name in _SECRET_PATTERNS:
        if pat.search(out):
            flags.append(f"secret:{name}")
            out = pat.sub("[redacted]", out)
    for pat, repl in _PII_PATTERNS:
        if pat.search(out):
            flags.append("pii")
            out = pat.sub(repl, out)
    if allowed_urls is not None:
        allowed = {u.rstrip("/") for u in allowed_urls}

        def _keep(m: re.Match) -> str:
            url = m.group(0).rstrip(".,;")
            if url.rstrip("/") in allowed:
                return m.group(0)
            flags.append("url-removed")
            return "[link removed]"

        out = _MD_URL.sub(_keep, out)
    return GuardResult(True, text=out, flags=sorted(set(flags)))


_URL_KEYS = {"url", "thumb", "credit_url", "page_url", "provider_url", "license_url"}   # validated by the tools that produce them


def scrub_tree(obj, settings: Settings, allowed_urls: set[str] | None = None):
    """Apply the output guard to every string in a nested structure (what the UI renders directly).
    -> (clean_obj, flags). Raises PromptLeak if the canary shows up anywhere."""
    flags: list[str] = []

    def walk(o, key=None):
        if isinstance(o, str):
            if key in _URL_KEYS:
                return o
            r = check_output(o, settings, allowed_urls)
            if not r.allowed:
                raise PromptLeak(r.reason or "blocked")
            flags.extend(r.flags)
            return r.text
        if isinstance(o, dict):
            return {k: walk(v, k) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [walk(v, key) for v in o]
        return o

    return walk(obj), sorted(set(flags))


class PromptLeak(Exception):
    pass


__all__ = ["GuardResult", "PromptLeak", "check_input", "check_output", "scrub_tree"]
