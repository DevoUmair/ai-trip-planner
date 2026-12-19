"""Hotel worker: live prices (SerpApi) when available, else web search -> LLM extraction over fenced snippets."""
from __future__ import annotations

import logging
from datetime import timedelta

from agent.travel.workers.common import feedback_for
from agent.travel.workers.estimates import EST_HOTEL
from prompt_library import travel_prompts as P
from schemas import HotelList, HotelOption, TripRequest
from security.injection import wrap_untrusted
from tools.flight_search_tool import pick_departure_date

log = logging.getLogger("travel.workers.hotel")

MIN_NIGHTLY = {1: 6, 2: 12, 3: 20, 4: 40, 5: 70}      # below this a "nightly price" from a web snippet is not believable


def _estimated_hotels(stars: int, dest: str) -> list[dict]:
    s = stars or 3
    return [HotelOption(name=f"Typical {s}-star hotel in {dest}", stars=s, price_per_night_usd=EST_HOTEL[s],
                        source="estimate").model_dump()]


def hotel_worker(state: dict, deps) -> dict:
    req = TripRequest.model_validate(state["request"])
    vals = state["resolved"]["values"]
    stars, level = vals.get("hotel_stars", 3), vals.get("budget_level", "mid")
    place = f"{req.gateway}, {req.destination}" if req.gateway else req.destination
    if deps.hotel_search:
        check_in = pick_departure_date(vals.get("season"), req.start_date)
        live = deps.hotel_search(place, check_in, check_in + timedelta(days=req.days or 1), stars, min(req.travelers, 2))
        if live:                                                # structured data: no LLM extraction needed
            return {"draft": {"hotels": [h.model_dump() for h in live], "hotel_search_stars": stars}, "warnings": []}
    themes = " ".join(req.interests)
    results = deps.web_search(f"best {stars} star {themes} hotels in {place} {level} prices per night".replace("  ", " "))
    warns: list[str] = []
    hotels: list[dict] = []
    if results:
        try:
            data = wrap_untrusted([(r["url"] or "web", f'{r["title"]}. {r["content"]}') for r in results])
            user = (f"Traveller wants {stars}-star, {level} budget in {place}."
                    f"{(' Interests: ' + themes + '.') if themes else ''}\n"
                    f"{('Fix this: ' + feedback_for(state, 'hotel')) if feedback_for(state, 'hotel') else ''}\n{data}")
            parsed = deps.llm.structured(HotelList, P.system(P.WORKER_HOTELS, deps.settings.canary), user)
            allowed = {r["url"] for r in results if r["url"]}
            for h in parsed.hotels[:6]:
                if not h.in_destination:
                    continue                                    # a hotel elsewhere must never price this trip
                if h.price_per_night_usd and h.price_per_night_usd < MIN_NIGHTLY.get(h.stars or stars, 8):
                    h.price_per_night_usd = None                # implausible web number: keep the hotel, drop the price
                h.url = h.url if h.url in allowed else None
                hotels.append(h.model_dump())
        except Exception:
            log.exception("hotel extraction failed")
            warns.append("Hotel extraction failed; showing estimates.")
    if not hotels:
        hotels = _estimated_hotels(stars, req.destination or "destination")
        warns.append("No live hotel data: hotel price is an estimate.")
    return {"draft": {"hotels": hotels}, "warnings": warns}
