from __future__ import annotations

import logging
import os
import secrets
from dataclasses import dataclass, field
from functools import lru_cache

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("travel")


def _bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    # Brand (change here or via env; the UI and prompts read these)
    brand_name: str = field(default_factory=lambda: os.getenv("BRAND_NAME", "Believe It AI"))
    brand_company: str = field(default_factory=lambda: os.getenv("BRAND_COMPANY", "Believe It Tours"))
    brand_tagline: str = field(default_factory=lambda: os.getenv("BRAND_TAGLINE", "Your next journey starts here."))
    # WhatsApp number (digits only, with country code) that plans can be sent to. Empty hides the button.
    brand_whatsapp: str = field(default_factory=lambda: "".join(ch for ch in os.getenv("BRAND_WHATSAPP", "94774323187") if ch.isdigit()))

    brand_url: str = field(default_factory=lambda: os.getenv("BRAND_URL", "https://www.believeittours.com"))   # sent in the User-Agent

    # LLM
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "groq"))
    groq_api_key: str | None = field(default_factory=lambda: os.getenv("GROQ_API_KEY"))
    groq_model: str = field(default_factory=lambda: os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"))
    anthropic_api_key: str | None = field(default_factory=lambda: os.getenv("ANTHROPIC_API_KEY"))
    anthropic_model: str = field(default_factory=lambda: os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5"))
    # Judge can use a different (ideally stronger/independent) model
    judge_model: str | None = field(default_factory=lambda: os.getenv("JUDGE_MODEL", "qwen/qwen3.8-27b" if os.getenv("LLM_PROVIDER", "groq") == "groq" else None))

    # Data sources
    tavily_api_key: str | None = field(default_factory=lambda: os.getenv("TAVILY_API_KEY"))
    serp_api_key: str | None = field(default_factory=lambda: os.getenv("SERP_API_KEY"))   # live fares + hotel prices
    amadeus_client_id: str | None = field(default_factory=lambda: os.getenv("AMADEUS_CLIENT_ID"))
    amadeus_client_secret: str | None = field(default_factory=lambda: os.getenv("AMADEUS_CLIENT_SECRET"))
    amadeus_base_url: str = field(default_factory=lambda: os.getenv("AMADEUS_BASE_URL", "https://test.api.amadeus.com"))
    aviationstack_api_key: str | None = field(default_factory=lambda: os.getenv("AVIATIONSTACK_API_KEY"))
    openweather_api_key: str | None = field(default_factory=lambda: os.getenv("OPENWEATHERMAP_API_KEY"))
    pexels_api_key: str | None = field(default_factory=lambda: os.getenv("PEXELS_API_KEY"))     # optional; Pexels paused new keys
    images_enabled: bool = field(default_factory=lambda: _bool("IMAGES_ENABLED", True))        # Wikimedia Commons, no key needed

    # Storage / auth
    db_path: str = field(default_factory=lambda: os.getenv("AVIATION_DB_PATH", "data/aviation.db"))
    jwt_secret: str = field(default_factory=lambda: _jwt_secret())
    jwt_ttl_minutes: int = field(default_factory=lambda: int(os.getenv("JWT_TTL_MINUTES", "480")))

    # Harness limits
    max_review_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_REVIEW_ROUNDS", "2")))
    max_judge_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_JUDGE_ROUNDS", "1")))
    max_edit_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_EDIT_ROUNDS", "3")))
    max_ask_rounds: int = field(default_factory=lambda: int(os.getenv("MAX_ASK_ROUNDS", "3")))
    judge_floor_score: float = field(default_factory=lambda: float(os.getenv("JUDGE_FLOOR_SCORE", "5.0")))  # below: "not ready"
    judge_min_score: float = field(default_factory=lambda: float(os.getenv("JUDGE_MIN_SCORE", "7.0")))
    llm_review: bool = field(default_factory=lambda: _bool("LLM_REVIEW", True))
    max_input_chars: int = field(default_factory=lambda: int(os.getenv("MAX_INPUT_CHARS", "1500")))
    rate_limit_per_min: int = field(default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MIN", "20")))

    # Guest mode: no account, nothing persisted, tighter limits (every guest call costs LLM money)
    allow_guests: bool = field(default_factory=lambda: _bool("ALLOW_GUESTS", True))
    guest_ttl_minutes: int = field(default_factory=lambda: int(os.getenv("GUEST_TTL_MINUTES", "120")))
    guest_rate_limit_per_min: int = field(default_factory=lambda: int(os.getenv("GUEST_RATE_LIMIT_PER_MIN", "4")))
    guest_sessions_per_hour_per_ip: int = field(default_factory=lambda: int(os.getenv("GUEST_SESSIONS_PER_HOUR_PER_IP", "10")))

    # Memory
    infer_min_evidence: int = field(default_factory=lambda: int(os.getenv("INFER_MIN_EVIDENCE", "2")))
    infer_min_share: float = field(default_factory=lambda: float(os.getenv("INFER_MIN_SHARE", "0.6")))

    # Per-process canary: planted in system prompts; if it ever shows up in output, the prompt leaked.
    canary: str = field(default_factory=lambda: "CANARY-" + secrets.token_hex(6))


def _jwt_secret() -> str:
    s = os.getenv("JWT_SECRET")
    if not s:
        log.warning("JWT_SECRET not set: using an ephemeral secret; tokens die on restart.")
        s = secrets.token_urlsafe(32)
    return s


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
