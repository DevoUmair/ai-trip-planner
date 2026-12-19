"""Destination Scout: the agent that picks WHERE to go when the traveller hasn't.

Runs after preferences are known and before the workers. Two nodes on purpose:
  scout_destinations  - web search + LLM (costly, non-deterministic), stores its ideas in state
  choose_destination  - only the human pause. LangGraph re-runs an interrupted node from the top on resume, so
                        keeping the LLM out of it guarantees the user's pick matches what they were shown.
"""
from __future__ import annotations

import logging
import re

from langgraph.types import interrupt

from agent.travel.state import Deps, State
from agent.travel.workers.estimates import EST_DAILY, EST_HOTEL
from prompt_library import travel_prompts as P
from schemas import DestinationIdea, DestinationIdeas, TripRequest
from security.injection import sanitize_untrusted, scan_injection, wrap_untrusted
from tools.flight_search_tool import EST_FARE, resolve_iata

log = logging.getLogger("travel.scout")

# Too big to plan as one place: offer regions instead of mixing far-apart cities into one trip.
LARGE_COUNTRIES = {"usa", "united states", "united states of america", "america", "canada", "australia", "china", "india",
                   "russia", "brazil"}

# Used only if the live search / model cannot produce a usable list (clearly better than failing the trip).
FALLBACK = {
    "safari": [("Kenya", "Nairobi", "Classic savannah safaris including the Maasai Mara.", "Jul-Oct"),
               ("Tanzania", "Arusha", "Serengeti and Ngorongoro Crater game drives.", "Jun-Oct"),
               ("South Africa", "Johannesburg", "Kruger National Park with easy self-drive or lodge stays.", "May-Sep")],
    "beach": [("Sri Lanka", "Colombo", "Palm beaches with culture close by.", "Dec-Mar"),
              ("Maldives", "Male", "Island resorts and clear lagoons.", "Nov-Apr"),
              ("Thailand", "Phuket", "Lively islands for every budget.", "Nov-Mar")],
    "any": [("Sri Lanka", "Colombo", "Beaches, hill country and wildlife in one trip.", "Dec-Mar"),
            ("Thailand", "Bangkok", "Food, temples and islands at good value.", "Nov-Feb"),
            ("Malaysia", "Kuala Lumpur", "Cities, rainforest and islands with easy transport.", "Mar-Sep")],
}


def needs_scout(req: TripRequest) -> bool:
    if req.gateway:                                             # already chosen
        return False
    if not req.destination:
        return req.destination_flexible or bool(req.interests)
    return req.destination.strip().lower() in LARGE_COUNTRIES or resolve_iata(req.destination) is None


def rough_estimate(values: dict, req: TripRequest) -> float:
    """Same tables the budget agent falls back to. NOT country-specific, and labelled that way in the UI."""
    days, rooms = req.days or 1, max(1, (req.travelers + 1) // 2)
    return round(EST_FARE.get(values.get("cabin", "economy"), 450.0) * req.travelers
                 + EST_HOTEL.get(values.get("hotel_stars", 3), 75.0) * days * rooms
                 + EST_DAILY.get(values.get("budget_level", "mid"), 120.0) * days * req.travelers, 2)


def _clean(idea: DestinationIdea, n: int) -> dict | None:
    """Model/web text -> a safe option. Rejected unless the arrival city maps to a real airport."""
    name = sanitize_untrusted(idea.name, 40).strip()
    # models write "Nairobi (NBO)", "Nairobi, Kenya" or "Arusha / Kilimanjaro": take the first form that has an airport
    raw = sanitize_untrusted(idea.gateway_city, 60)
    city = next((c for c in (p.strip() for p in re.split(r"[(),/]| or ", raw)) if c and resolve_iata(c)), "")
    if not name or not city:
        return None
    return {"id": f"d{n}", "name": name, "country": sanitize_untrusted(idea.country, 40), "gateway_city": city,
            "why": sanitize_untrusted(idea.why, 180), "best_months": sanitize_untrusted(idea.best_months, 40)}


def _fallback(req: TripRequest) -> list[dict]:
    key = next((k for k in ("safari", "beach") if any(k in i for i in req.interests)), "any")
    return [o for n, (name, city, why, months) in enumerate(FALLBACK[key], 1)
            if (o := _clean(DestinationIdea(name=name, country=name, gateway_city=city, why=why, best_months=months), n))]


def make_scout_nodes(deps: Deps) -> dict:
    def scout_destinations(state: State):
        req = TripRequest.model_validate(state["request"])
        if not needs_scout(req):
            return {}
        vals = state["resolved"]["values"]
        season, level = vals.get("season", "any season"), vals.get("budget_level", "mid")
        themes = ", ".join(req.interests) or "a great holiday"
        where = f"in {req.destination}" if req.destination else "in the world"
        options: list[dict] = []
        try:
            results = deps.web_search(f"best places {where} for {themes} in {season} {req.days} days")
            data = wrap_untrusted([(r["url"] or "web", f'{r["title"]}. {r["content"]}') for r in results]) if results else ""
            user = (f"Named destination: {req.destination or 'none, you choose'}. Interests: {themes}. Season: {season}. "
                    f"Days: {req.days}. Budget level: {level}. Departing from: {vals.get('home_airport') or req.origin}.\n{data}")
            for attempt in (1, 2):                             # models sometimes return an empty list: ask once more
                ideas = deps.llm.structured(DestinationIdeas, P.system(P.DESTINATION_SCOUT, deps.settings.canary), user).ideas
                options = [o for n, i in enumerate(ideas[:4], 1) if (o := _clean(i, n))][:3]
                if options:
                    break
                log.warning("scout attempt %s gave no usable destination (%s returned)", attempt, len(ideas))
        except Exception:
            log.exception("destination scout failed; using fallback ideas")
        if not options:
            if req.destination:                                 # named but unknown place: plan it as written
                return {"warnings": [f"I couldn't find an airport for {req.destination}; flights may be missing."]}
            options = [{**o, "standard": True} for o in _fallback(req)]
        return {"destination_options": options}

    def choose_destination(state: State):
        options = state.get("destination_options") or []
        req = TripRequest.model_validate(state["request"])
        if not options or not needs_scout(req):
            return {}
        estimate = rough_estimate(state["resolved"]["values"], req)
        themes = " and ".join(req.interests) or "your trip"
        lead = (f"{req.destination} is big, so pick one area to focus on." if req.destination
                else f"Here are three good fits for {themes}. Pick one and I'll plan it.")
        if any(o.get("standard") for o in options):             # be honest when live suggestions weren't available
            lead += " (Live suggestions weren't available, so these come from our standard list.)"
        reply = interrupt({"type": "destination_choice", "message": lead, "options": options,
                           "days": req.days, "estimate_usd": estimate, "cap_usd": req.budget_total_usd})
        reply = reply if isinstance(reply, dict) else {}
        typed = sanitize_untrusted(str(reply.get("other", "")), 60).strip()
        if typed and not scan_injection(typed) and resolve_iata(typed):
            req.destination, req.gateway = typed, typed
        else:
            pick = next((o for o in options if o["id"] == reply.get("choice")), options[0])
            # plan by country (searches work far better than with a marketing label); a large country keeps the region
            country = "" if req.destination else pick["country"]
            req.destination, req.gateway = country or pick["name"], pick["gateway_city"]
        req.destination_flexible = False
        return {"request": req.model_dump(), "destination_options": []}

    return {"nodes": {"scout_destinations": scout_destinations, "choose_destination": choose_destination}, "routes": {}}
