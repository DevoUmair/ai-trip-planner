"""Stage 2 - planning: the manager decides which workers run; workers fan out in parallel; then synthesis."""
from __future__ import annotations

import logging

from langgraph.types import Send

from agent.travel.state import WORKERS, Deps, State
from agent.travel.workers import compute_budget, flight_worker, hotel_worker, itinerary_worker, places_worker

log = logging.getLogger("travel.planning")


def make_planning_nodes(deps: Deps) -> dict:
    def manager(state: State):
        """First pass: all workers. Later passes: only the workers the reviewer/user named in `feedback`."""
        fb = state.get("feedback") or {}
        run = list(WORKERS) if not state.get("draft") else [w for w in WORKERS if w in fb]
        return {"to_run": run}

    def route_workers(state: State):
        run = state.get("to_run") or []
        return [Send(f"{w}_worker", state) for w in run] if run else "synthesize"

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

    return {"nodes": {"manager": manager, "synthesize": synthesize,
                      "flight_worker": lambda st: flight_worker(st, deps),
                      "hotel_worker": lambda st: hotel_worker(st, deps),
                      "places_worker": lambda st: places_worker(st, deps)},
            "routes": {"route_workers": route_workers}}
