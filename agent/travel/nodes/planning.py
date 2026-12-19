"""Stage 2 - planning: the manager decides which workers run; workers fan out in parallel; then synthesis."""
from __future__ import annotations

import logging

from langgraph.types import Send, interrupt

from agent.travel.state import WORKERS, Deps, State
from agent.travel.workers import compute_budget, flight_worker, hotel_worker, itinerary_worker, places_worker
from agent.travel.workers.optimizer import fit_to_budget
from schemas import TripRequest

log = logging.getLogger("travel.planning")


def make_planning_nodes(deps: Deps) -> dict:
    def manager(state: State):
        """First pass: all workers. Later passes: only the workers the reviewer/user named in `feedback`."""
        fb = state.get("feedback") or {}
        run = list(WORKERS) if not state.get("draft") else [w for w in WORKERS if w in fb]
        return {"to_run": run}

    def route_workers(state: State):
        run = state.get("to_run") or []
        return [Send(f"{w}_worker", state) for w in run] if run else "budget_gate"

    def budget_gate(state: State):
        """Fit the trip to the user's budget BEFORE writing the itinerary (so no LLM time is wasted on a plan that won't fit).

        Only active when the user stated a budget. Levers alone fit it -> adjust and say what changed. Otherwise pause
        (HITL) and let the user choose; cutting days or exceeding the budget is never done silently. Runs once per trip."""
        req = TripRequest.model_validate(state["request"])
        cap = req.budget_total_usd
        if not cap or state.get("budget_fit"):
            return {}
        fit = fit_to_budget(state, cap)
        if fit["status"] == "within":
            return {"budget_fit": {"status": "within", "cap": cap}}
        if fit["status"] == "adjusted":
            return _apply(state, req, cap, fit["values"], req.days, "adjusted", fit["total"], [s["text"] for s in fit["steps"]])
        options = fit["options"]
        reply = interrupt({
            "type": "budget_choice", "cap_usd": cap, "days": req.days, "destination": req.destination,
            "estimated_usd": fit["base_total"], "lowest_usd": fit["floor_total"],
            "message": (f"Your ${cap:,.0f} budget can't cover {req.days} days in {req.destination} with your preferences "
                        f"(estimated ${fit['base_total']:,.0f}; the leanest version is about ${fit['floor_total']:,.0f}). "
                        "Prices are estimates. How would you like to continue?"),
            "options": [{k: v for k, v in o.items() if k != "values"} for o in options]})
        wanted = str((reply or {}).get("choice", "")) if isinstance(reply, dict) else ""
        pick = next((o for o in options if o["id"] == wanted), options[0])
        status = "shortened" if pick["id"] == "shorter" else "over_accepted"
        return _apply(state, req, cap, pick["values"], pick["days"], status, pick["total_usd"], pick["changes"])

    def _apply(state, req, cap, values, days, status, total, changes):
        """Write the chosen preferences/days into the state the workers read. The profile itself is never touched."""
        res = dict(state["resolved"])
        changed = {f: res["values"][f] for f in values if f in res["values"] and values[f] != res["values"][f]}
        res["values"] = {**res["values"], **values}
        res["sources"] = {**res["sources"], **{f: "budget" for f in changed}}
        res["budget_original"] = changed                           # memory_writer restores these: the user's taste is unchanged
        req.days = days
        update = {"request": req.model_dump(), "resolved": res}
        # Prices on screen must match the class being budgeted: search again for a cheaper cabin or hotel class.
        draft, warnings = dict(state.get("draft") or {}), []
        redo = [w for field, w in (("cabin", flight_worker), ("hotel_stars", hotel_worker)) if field in changed]
        for worker in redo:
            out = worker({**state, **update}, deps)
            draft.update(out["draft"])
            warnings += out["warnings"]
        if redo:
            total = compute_budget({**state, **update, "draft": draft})["total_usd"]
            update |= {"draft": draft, "warnings": warnings}
        return {**update, "budget_fit": {"status": status, "cap": cap, "total": total, "changes": changes,
                                         "over_by": round(max(0.0, total - cap), 2)}}

    def synthesize(state: State):
        warnings: list[str] = []
        budget = compute_budget(state)
        staged = {**state, "draft": {**(state.get("draft") or {}), "budget": budget}}
        try:
            plan = itinerary_worker(staged, deps)
        except Exception:
            log.exception("itinerary failed")
            plan, warnings = {"itinerary": "", "itinerary_days": [], "tips": []}, ["Itinerary generation failed."]
        return {"draft": {"budget": budget, **plan}, "warnings": warnings}

    return {"nodes": {"manager": manager, "budget_gate": budget_gate, "synthesize": synthesize,
                      "flight_worker": lambda st: flight_worker(st, deps),
                      "hotel_worker": lambda st: hotel_worker(st, deps),
                      "places_worker": lambda st: places_worker(st, deps)},
            "routes": {"route_workers": route_workers}}
