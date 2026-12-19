import logging

from fastapi import APIRouter, Depends, HTTPException, Request

from agent.travel.service import PlannerService
from api.dependencies import current_user, planner, rate_limited
from api.models import ChatIn, ResumeIn
from security.auth import AuthContext

log = logging.getLogger("travel.api")
router = APIRouter(tags=["planner"])


@router.get("/progress/{run_id}")
def progress(run_id: str, user: AuthContext = Depends(current_user), svc: PlannerService = Depends(planner)):
    return {"events": svc.activity(user.user_id, run_id)}


@router.post("/chat")
def chat(body: ChatIn, request: Request, user: AuthContext = Depends(current_user),
         svc: PlannerService = Depends(planner)):
    rate_limited(request, user)
    try:
        return svc.start(user.user_id, body.message, persist=not user.is_guest, run_id=body.run_id)
    except Exception:
        log.exception("chat failed")
        raise HTTPException(500, "Something went wrong planning your trip.")


@router.post("/resume")
def resume(body: ResumeIn, request: Request, user: AuthContext = Depends(current_user),
           svc: PlannerService = Depends(planner)):
    rate_limited(request, user)
    try:
        return svc.resume(user.user_id, body.thread_id, body.value, run_id=body.run_id)
    except PermissionError:
        raise HTTPException(404, "Unknown thread.")      # 404 not 403: don't confirm other users' threads exist
    except ValueError as e:
        raise HTTPException(409, str(e))
    except Exception:
        log.exception("resume failed")
        raise HTTPException(500, "Something went wrong continuing your trip.")
