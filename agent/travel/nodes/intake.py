"""Stage 1 - intake: security gate, understanding, profile, and asking ONLY for what is missing."""
from __future__ import annotations

import logging

from agent.travel.state import Deps, State
from memory.preferences import QUESTIONS, coerce_answers, resolve
from prompt_library import travel_prompts as P
from schemas import CORE_PREF_FIELDS, Preferences, TripRequest
from schemas.trip import is_vague_place
from security.guardrails import check_input
from security.injection import scan_injection, wrap_user
from langgraph.types import interrupt
from tools.flight_search_tool import resolve_iata

log = logging.getLogger("travel.intake")


def make_intake_nodes(deps: Deps) -> dict:
    s = deps.settings

    def guard_input(state: State):
        res = check_input(state.get("raw_input", ""), s)
        if not res.allowed:
            log.warning("input blocked user=%s reason=%s flags=%s", state.get("user_id"), res.reason, res.flags)
            return {"status": "blocked", "answer": res.message}
        return {"raw_input": res.text, "status": "running"}

    def understand(state: State):
        try:
            req = deps.llm.structured(TripRequest, P.system(P.PARSE_REQUEST, s.canary), wrap_user(state["raw_input"]))
        except Exception as e:
            log.exception("understand failed")
            if getattr(e, "status_code", None) == 429:              # not the user's wording: say what really happened
                return {"status": "error", "answer": "The AI service has reached its usage limit. Please try again in a few minutes."}
            return {"status": "error", "answer": "Sorry, I couldn't understand that request. Please rephrase it."}
        if not req.in_scope:
            return {"status": "out_of_scope", "answer": "I can help with trip, flight and hotel planning. "
                                                         "Tell me where you'd like to go and for how long."}
        return {"request": req.model_dump()}

    def load_profile(state: State):
        if not state.get("persist", True):
            return {"profile": {}, "recent_trips": []}
        return {"profile": deps.store.get_preferences(state["user_id"]),
                "recent_trips": deps.store.list_trips(state["user_id"], 3)}

    def resolve_node(state: State):
        res = resolve(state.get("profile") or {}, TripRequest.model_validate(state["request"]), s)
        return {"resolved": res.to_dict(), "missing": res.missing}

    def ask_missing(state: State):
        """HITL. Re-executes from the top on resume, so everything before interrupt() is side-effect free."""
        missing = list(state["missing"])
        reply = interrupt({
            "type": "missing_info", "fields": missing,
            "questions": {f: QUESTIONS[f] for f in missing},
            "known": state["resolved"]["values"],
            "message": ("Thanks, I've noted what you told me. I only need these few details." if not state.get("persist", True)
                        else "I already know the rest from your profile; I only need these.")})
        answers = (reply or {}).get("answers", {}) if isinstance(reply, dict) else {}
        answers = {k: v for k, v in answers.items() if k in missing}
        clean = {k: v for k, v in answers.items() if not scan_injection(str(v))}   # answers are user text too
        accepted, _rejected = coerce_answers(clean, resolve_iata)
        req = TripRequest.model_validate(state["request"])
        prefs = {k: v for k, v in accepted.items() if k in CORE_PREF_FIELDS}
        if "destination" in accepted:
            answer = str(accepted["destination"])[:60]
            req.destination, req.destination_flexible = (None, True) if is_vague_place(answer) else (answer, False)
        if "days" in accepted:
            req.days = accepted["days"]
        req.overrides = Preferences.model_validate({**req.overrides.known(), **prefs})
        if prefs and state.get("persist", True) and (reply or {}).get("remember", True):
            deps.store.set_explicit(state["user_id"], prefs)
        return {"request": req.model_dump(), "ask_rounds": state.get("ask_rounds", 0) + 1}

    def abort(state: State):
        return {"status": "aborted", "answer": "I still need a few details to plan your trip. Please start again."}

    def after_guard(state: State):
        return "end" if state.get("status") == "blocked" else "understand"

    def after_understand(state: State):
        return "end" if state.get("status") in ("error", "out_of_scope") else "load_profile"

    def after_resolve(state: State):
        if not state["missing"]:
            return "manager"
        return "abort" if state.get("ask_rounds", 0) >= s.max_ask_rounds else "ask_missing"

    return {"nodes": {"guard_input": guard_input, "understand": understand, "load_profile": load_profile,
                      "resolve": resolve_node, "ask_missing": ask_missing, "abort": abort},
            "routes": {"after_guard": after_guard, "after_understand": after_understand,
                       "after_resolve": after_resolve}}
