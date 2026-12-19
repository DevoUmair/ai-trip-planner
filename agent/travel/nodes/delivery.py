"""Stage 4 - delivery: output guard, human approval (HITL), and memory write-back."""
from __future__ import annotations

import logging

from langgraph.graph import END
from langgraph.types import interrupt

from agent.travel.formatting import build_plan_data, compose_plan
from agent.travel.state import WORKERS, Deps, State
from agent.travel.workers import media_worker
from schemas import TripRequest
from security.guardrails import PromptLeak, check_input, check_output, scrub_tree
from security.injection import sanitize_untrusted

log = logging.getLogger("travel.delivery")


def make_delivery_nodes(deps: Deps) -> dict:
    s = deps.settings

    def media(state: State):
        """Licensed photos, fetched once the plan is final (not on every review/judge retry)."""
        try:
            return media_worker(state, deps)
        except Exception:
            log.exception("media stage failed")
            return {"warnings": ["Photos are unavailable right now; the plan is shown without them."]}

    def output_guard(state: State):
        """Guard BOTH renderings of the plan: the Markdown and the structured data the UI draws directly."""
        text, urls = compose_plan(state)
        res = check_output(text, s, allowed_urls=urls)
        if not res.allowed:
            log.error("output blocked reason=%s", res.reason)
            return {"status": "blocked", "answer": res.message}
        try:
            data, _flags = scrub_tree(build_plan_data(state), s, allowed_urls=urls)
        except PromptLeak:
            log.error("output blocked (structured data leaked the canary)")
            return {"status": "blocked", "answer": "I couldn't produce a safe answer for that request."}
        return {"final": res.text, "plan_data": data, "status": "awaiting_approval"}

    def approval(state: State):
        """HITL. approve -> memory_writer | edit -> manager (regenerate with feedback) | reject -> end."""
        b = (state.get("draft") or {}).get("budget") or {}
        over = bool(b.get("cap_usd") and b["total_usd"] > b["cap_usd"] * 1.10
                    and (state.get("budget_fit") or {}).get("status") != "over_accepted")
        judge = state.get("judge") or {}
        low = bool(judge and not judge.get("unverified") and judge.get("overall", 10) < s.judge_floor_score)
        problems = [i["problem"] for i in (state.get("review") or {}).get("issues", [])][:4] if low else []
        reply = interrupt({
            "low_quality": low, "problems": problems,
            "type": "approval", "plan": state["final"], "data": state.get("plan_data"), "budget": b, "budget_warning": over,
            "quality": {k: v for k, v in (state.get("judge") or {}).items() if k in ("overall", "passed")},
            "conflicts": (state.get("resolved") or {}).get("conflicts", []),
            "note": state.get("approval_note", ""), "options": ["approve", "edit", "reject"]})
        decision = str((reply or {}).get("decision", "")).lower() if isinstance(reply, dict) else ""
        if decision == "approve":
            return {"decision": "approve", "approval_note": ""}
        if decision == "reject":
            return {"decision": "reject", "status": "rejected", "answer": "Okay, I've discarded this plan."}
        if decision == "edit":
            text = str((reply or {}).get("feedback", ""))[:400]
            if state.get("edit_rounds", 0) >= s.max_edit_rounds:
                return {"decision": "retry", "approval_note": "Edit limit reached: please approve or reject."}
            guard = check_input(text, s)
            if not guard.allowed:
                return {"decision": "retry", "approval_note": "That edit request was ignored: " + (guard.message or "")}
            fb = sanitize_untrusted(guard.text, 300)
            return {"decision": "edit", "edit_rounds": state.get("edit_rounds", 0) + 1, "review_round": 0,
                    "judge_round": 0,
                    "feedback": {w: f"User requested change: {fb}" for w in WORKERS + ["itinerary"]}}
        return {"decision": "retry", "approval_note": "Please choose approve, edit or reject."}

    def route_approval(state: State):
        return {"approve": "memory_writer", "edit": "manager", "reject": END}.get(state["decision"], "approval")

    def after_output_guard(state: State):
        return "end" if state.get("status") == "blocked" else "approval"

    def memory_writer(state: State):
        if not state.get("persist", True):                      # guest: approve is just "done", nothing is stored
            return {"status": "done", "answer": state["final"]}
        req = TripRequest.model_validate(state["request"])
        v = {**state["resolved"]["values"], **(state["resolved"].get("budget_original") or {})}   # taste, not budget tweaks
        try:  # structured, validated fields only: web text can never poison long-term memory
            deps.store.record_trip(state["user_id"], {
                "destination": req.destination, "days": req.days, "season": v.get("season"),
                "hotel_stars": v.get("hotel_stars"), "budget_level": v.get("budget_level"), "cabin": v.get("cabin"),
                "total_usd": ((state.get("draft") or {}).get("budget") or {}).get("total_usd")})
        except Exception:
            log.exception("memory write failed")
        return {"status": "done", "answer": state["final"]}

    return {"nodes": {"media": media, "output_guard": output_guard, "approval": approval, "memory_writer": memory_writer},
            "routes": {"route_approval": route_approval, "after_output_guard": after_output_guard}}
