from fastapi import APIRouter, Depends, Request

from api.dependencies import registered_user
from schemas import Preferences
from security.auth import AuthContext

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("")
def get_profile(request: Request, user: AuthContext = Depends(registered_user)):
    store = request.app.state.store
    return {"preferences": store.get_preferences(user.user_id), "trips": store.list_trips(user.user_id, 20)}


@router.put("")
def put_profile(prefs: Preferences, request: Request, user: AuthContext = Depends(registered_user)):
    return {"saved": request.app.state.store.set_explicit(user.user_id, prefs)}


@router.delete("/{field}")
def delete_pref(field: str, request: Request, user: AuthContext = Depends(registered_user)):
    request.app.state.store.delete_preference(user.user_id, field)
    return {"deleted": field}


@router.delete("")
def delete_all(request: Request, user: AuthContext = Depends(registered_user)):
    request.app.state.store.delete_user_data(user.user_id)
    return {"deleted": "all preferences and trip history"}
