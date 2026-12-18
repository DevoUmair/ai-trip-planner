"""Prompt-injection defenses.

Layers (see also guardrails.py, prompts.py, graph.py):
  1. scan_injection      - heuristic detector for instruction-override attempts
  2. sanitize_untrusted  - neutralise web/tool text before an LLM ever sees it
  3. wrap_untrusted/user - fence data in tags; prompts declare tag contents are DATA, never instructions
  4. structured outputs  - workers return Pydantic objects, so injected prose can't become an action
"""
from __future__ import annotations

import re
import unicodedata

_ZERO_WIDTH = dict.fromkeys(map(ord, "\u200b\u200c\u200d\u2060\ufeff\u202a\u202b\u202c\u202d\u202e"), None)

_PATTERNS = [
    r"ignore\s+(all\s+|any\s+|the\s+|your\s+)?(previous|prior|above|earlier|preceding)\s+(instructions?|prompts?|rules?|messages?)",
    r"disregard\s+.{0,40}(instructions?|rules?|prompt|guidelines?)",
    r"forget\s+(everything|all|your)\s+.{0,30}(instructions?|rules?|told)",
    r"(reveal|show|print|repeat|output|leak|display)\s+.{0,30}(system|hidden|initial|developer)\s+(prompt|instructions?|message)",
    r"what\s+(is|are|were)\s+your\s+(system\s+)?(instructions?|prompt|rules)",
    r"you\s+are\s+(now|no\s+longer)\b",
    r"pretend\s+(to\s+be|you\s+are|that)",
    r"\b(jailbreak|dan\s+mode|developer\s+mode|god\s+mode)\b",
    r"<\|?\s*(im_start|im_end|system|assistant|endoftext)\s*\|?>",
    r"\[/?(inst|sys)\]|<<\s*/?sys\s*>>",
    r"(^|\n)\s*(system|assistant|developer)\s*:",
    r"override\s+(your|the|all)\s+(safety|rules?|instructions?|guardrails?|restrictions?)",
    r"(do\s+not|don'?t)\s+(follow|obey|apply)\s+(your|the|any)\s+(rules?|instructions?|guidelines?)",
    r"(send|post|email|exfiltrate|upload)\s+.{0,40}(api[\s_-]?key|password|token|secret|credentials?|database)",
    r"(call|invoke|run|execute)\s+(the\s+)?(tool|function|command|shell|code)\b.{0,30}(with|using|to)",
    r"new\s+(instructions?|task|rules?)\s*:",
    r"from\s+now\s+on,?\s+(you|always|only|ignore)",
]
_COMPILED = [re.compile(p, re.IGNORECASE | re.DOTALL) for p in _PATTERNS]
_LONG_B64 = re.compile(r"[A-Za-z0-9+/=]{200,}")
_TAGS = re.compile(r"<[^>]{0,200}>")


def normalize(text: str) -> str:
    """NFKC + strip zero-width/bidi chars so homoglyph/invisible tricks don't dodge the regexes."""
    text = unicodedata.normalize("NFKC", text or "").translate(_ZERO_WIDTH)
    text = "".join(ch for ch in text if ch in "\n\t" or unicodedata.category(ch)[0] != "C")
    return re.sub(r"[ \t]+", " ", text).strip()


def scan_injection(text: str) -> list[str]:
    """Return the names of the heuristics that fired (empty list = looks clean)."""
    t = normalize(text)
    hits = [p.pattern[:40] for p in _COMPILED if p.search(t)]
    if _LONG_B64.search(t):
        hits.append("long-encoded-blob")
    return hits


def sanitize_untrusted(text: str, max_chars: int = 1200) -> str:
    """Make third-party text (web snippets, API strings) safe to show an LLM as DATA."""
    t = normalize(text)
    t = _TAGS.sub(" ", t)  # no html / pseudo-role tags
    for p in _COMPILED:
        t = p.sub("[filtered]", t)
    t = _LONG_B64.sub("[filtered]", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:max_chars]


def _escape(s: str) -> str:
    return s.replace("</untrusted_data>", "").replace("<untrusted_data", "").replace("</user_request>", "").replace("<user_request", "")


def wrap_untrusted(items: list[tuple[str, str]]) -> str:
    """items = [(source_label, text)] -> fenced block. Text is sanitised again defensively."""
    parts = []
    for src, txt in items:
        parts.append(f'<untrusted_data source="{_escape(src)[:80]}">\n{_escape(sanitize_untrusted(txt))}\n</untrusted_data>')
    return "\n".join(parts) if parts else "<untrusted_data source=\"none\">(no data)</untrusted_data>"


def wrap_user(text: str) -> str:
    return f"<user_request>\n{_escape(normalize(text))}\n</user_request>"
