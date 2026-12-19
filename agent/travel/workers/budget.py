"""Budget agent: deterministic arithmetic (no LLM maths) and hotel selection."""
from __future__ import annotations

from agent.travel.workers.estimates import EST_DAILY, EST_HOTEL
from schemas import Budget, FlightOption, HotelOption, TripRequest
from tools.flight_search_tool import _AIRPORTS, EST_FARE


def compute_budget(state: dict, values: dict | None = None, days: int | None = None) -> dict:
    """Deterministic budget agent: no LLM arithmetic.

    `values` / `days` let the budget optimizer ask "what would this cost with fewer stars / economy / fewer days?"
    without touching the state."""
    req = TripRequest.model_validate(state["request"])
    vals, draft = values if values is not None else state["resolved"]["values"], state.get("draft") or {}
    days = days or req.days or 1
    est: list[str] = []
    flights = [FlightOption.model_validate(f) for f in draft.get("flights", [])]
    # SerpApi and Amadeus totals already cover all adults; other sources carry no fare.
    # A fare for another cabin says nothing about what this one costs (the optimizer asks about cheaper cabins).
    priced = [f.price_usd for f in flights if f.price_usd is not None and f.source in ("serpapi", "amadeus")
              and f.cabin == vals.get("cabin", "economy")]
    if priced:
        flight_total = min(priced)
    else:
        flight_total = EST_FARE.get(vals.get("cabin", "economy"), 450.0) * req.travelers
        est.append("flights")
    hotels = [HotelOption.model_validate(h) for h in draft.get("hotels", [])]
    stars = vals.get("hotel_stars", 3)
    match = [h for h in hotels if h.price_per_night_usd and (h.stars is None or h.stars >= stars)]
    chosen = None
    live = bool(match) and any(h.source != "estimate" for h in match)
    # Live results were searched for one star class; a lower class is only priced by them if they are cheaper.
    if live and stars < draft.get("hotel_search_stars", stars):
        live = min(h.price_per_night_usd for h in match) <= EST_HOTEL.get(stars, 75.0)
    if live:
        # Stay where the flight lands: prefer hotels in the arrival airport's city, then cheapest.
        city = (_AIRPORTS.get(draft.get("dest_iata") or "", {}).get("city") or "").lower()
        local = [h for h in match if city and city in f"{h.name} {h.area or ''}".lower()]
        chosen = min(local or match, key=lambda h: h.price_per_night_usd)
        nightly = chosen.price_per_night_usd
    else:
        nightly = EST_HOTEL.get(stars, 75.0)
        est.append("hotels")
    rooms = max(1, (req.travelers + 1) // 2)
    hotel_total = nightly * days * rooms
    daily = vals.get("daily_budget_usd") or EST_DAILY.get(vals.get("budget_level", "mid"), 120.0)
    daily_total = daily * days * req.travelers
    if not vals.get("daily_budget_usd"):
        est.append("daily spend")
    cap = req.budget_total_usd or (vals["daily_budget_usd"] * (req.days or days) * req.travelers if vals.get("daily_budget_usd") else None)
    b = Budget(flights_usd=round(flight_total, 2), hotels_usd=round(hotel_total, 2), daily_spend_usd=round(daily_total, 2),
               total_usd=round(flight_total + hotel_total + daily_total, 2), cap_usd=cap, estimated_parts=est,
               selected_hotel=chosen.name if chosen else None, nightly_usd=round(nightly, 2))
    return b.model_dump()
