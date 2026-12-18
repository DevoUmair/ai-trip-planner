import sqlite3

from fastapi import APIRouter, HTTPException, Request

from api.dependencies import client_ip
from api.models import Credentials
from security.auth import hash_password, issue_guest_token, issue_token, validate_credentials, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register")
def register(c: Credentials, request: Request):
    st = request.app.state
    try:
        validate_credentials(c.email, c.password)
    except ValueError as e:
        raise HTTPException(422, str(e))
    try:
        uid = st.store.create_user(c.email, hash_password(c.password))
    except sqlite3.IntegrityError:
        raise HTTPException(409, "Could not register with those details.")
    return {"token": issue_token(st.settings, uid, "standard")}


@router.post("/login")
def login(c: Credentials, request: Request):
    st = request.app.state
    u = st.store.get_user_by_email(c.email)
    # same message for unknown user / bad password: no account enumeration
    if not u or not verify_password(c.password, u["pw_hash"]):
        raise HTTPException(401, "Invalid email or password.")
    return {"token": issue_token(st.settings, u["id"], u["tier"])}


@router.post("/guest")
def guest(request: Request):
    """Anonymous session: nothing is saved, so every preference is asked each time."""
    st = request.app.state
    if not st.settings.allow_guests:
        raise HTTPException(403, "Guest access is disabled. Please create an account.")
    if not st.guest_mint_limiter.allow(client_ip(request)):
        raise HTTPException(429, "Too many guest sessions from this network. Please try again later.")
    return {"token": issue_guest_token(st.settings), "guest": True}
