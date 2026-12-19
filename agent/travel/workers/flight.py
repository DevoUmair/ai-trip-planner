"""Flight worker: resolve airports, pick a date from the season, search fares."""
from __future__ import annotations

import logging
from datetime import timedelta

from schemas import TripRequest
from tools.flight_search_tool import pick_departure_date, resolve_iata

log = logging.getLogger("travel.workers.flight")


def flight_worker(state: dict, deps) -> dict:
    req = TripRequest.model_validate(state["request"])
    vals = state["resolved"]["values"]
    origin = resolve_iata(req.origin) or vals.get("home_airport")
    dest = resolve_iata(req.gateway) or resolve_iata(req.destination)
    if not origin or not dest:
        return {"draft": {"flights": []},
                "warnings": [f"Could not resolve airports (origin={origin}, destination={dest})."]}
    when = pick_departure_date(vals.get("season"), req.start_date)
    back = when + timedelta(days=req.days) if req.days else None
    try:
        flights, warns = deps.flight_search(origin, dest, when, vals.get("cabin", "economy"), req.travelers, back)
    except Exception as e:  # tools should not raise, but never trust that
        log.exception("flight search crashed")
        flights, warns = [], [f"Flight search unavailable ({type(e).__name__})."]
    return {"draft": {"flights": [f.model_dump() for f in flights], "depart_date": when.isoformat(),
                      "origin_iata": origin, "dest_iata": dest}, "warnings": warns}
