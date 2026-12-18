"""Credentials: scrypt password hashing, short-lived JWTs, rate limiting. Framework-free (no FastAPI here)."""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import time
from collections import defaultdict, deque
from dataclasses import dataclass

import jwt

from config.settings import Settings

_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,}$")


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class AuthContext:
    user_id: str
    tier: str

    @property
    def is_guest(self) -> bool:
        return self.tier == "guest"


def hash_password(pw: str) -> str:
    salt = os.urandom(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return f"{salt.hex()}:{h.hex()}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        salt_hex, h_hex = stored.split(":")
        h = hashlib.scrypt(pw.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(h.hex(), h_hex)
    except Exception:
        return False


def validate_credentials(email: str, password: str) -> None:
    """Raises ValueError with a user-safe message."""
    if not _EMAIL.match(email or ""):
        raise ValueError("Invalid email address.")
    if len(password or "") < 8 or len(password) > 128:
        raise ValueError("Password must be 8-128 characters.")


def issue_token(settings: Settings, user_id: str, tier: str) -> str:
    now = int(time.time())
    return jwt.encode({"sub": user_id, "tier": tier, "iat": now, "exp": now + settings.jwt_ttl_minutes * 60},
                      settings.jwt_secret, algorithm="HS256")


def issue_guest_token(settings: Settings) -> str:
    """Anonymous, short-lived identity. The id has no row in the users table, so nothing can be stored against it."""
    now = int(time.time())
    return jwt.encode({"sub": "guest:" + os.urandom(8).hex(), "tier": "guest", "iat": now,
                       "exp": now + settings.guest_ttl_minutes * 60}, settings.jwt_secret, algorithm="HS256")


def decode_token(settings: Settings, token: str) -> AuthContext:
    try:
        claims = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError as e:
        raise AuthError("Invalid or expired token.") from e
    return AuthContext(user_id=claims["sub"], tier=claims.get("tier", "standard"))


class RateLimiter:
    """Sliding window per key (in-memory; swap for Redis when scaling out)."""

    def __init__(self, limit: int, window_seconds: float = 60.0):
        self.limit = limit
        self.window = window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(now)
        return True
