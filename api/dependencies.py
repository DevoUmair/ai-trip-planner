"""FastAPI dependencies. user_id comes ONLY from the verified JWT, never from a request body."""
from __future__ import annotations

from fastapi import Depends, HTTPException, Request

from security.auth import AuthContext, AuthError, decode_token


def current_user(request: Request) -> AuthContext:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise HTTPException(401, "Missing bearer token.")
    try:
        return decode_token(request.app.state.settings, header[7:])
    except AuthError:
        raise HTTPException(401, "Invalid or expired token.")


def client_ip(request: Request) -> str:
    # NOTE: behind a reverse proxy, configure uvicorn --proxy-headers so this is the real client address.
    return request.client.host if request.client else "unknown"


def registered_user(user: AuthContext = Depends(current_user)) -> AuthContext:
    """Profile/history endpoints exist only for real accounts."""
    if user.is_guest:
        raise HTTPException(403, "Guests have no saved profile. Create a free account to save your preferences.")
    return user


def rate_limited(request: Request, user: AuthContext) -> None:
    st = request.app.state
    if user.is_guest:
        # Limit by token AND by IP: a guest can mint new tokens, so the token alone is not a real limit.
        ok = st.guest_limiter.allow(user.user_id) and st.guest_limiter.allow("ip:" + client_ip(request))
    else:
        ok = st.limiter.allow(user.user_id)
    if not ok:
        raise HTTPException(429, "Too many requests. Slow down.")


def planner(request: Request):
    """Lazy: building the real service needs LLM keys, so /health and /auth work without them."""
    st = request.app.state
    if st.service is None:
        from api.wiring import default_service
        from utils.llm_client import LLMUnavailable
        try:
            st.service = default_service(st.settings, st.store)
        except LLMUnavailable as e:
            raise HTTPException(503, f"Planner unavailable: {e}")
    return st.service
