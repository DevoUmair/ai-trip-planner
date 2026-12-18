"""Hotel worker: web search -> LLM extraction over sanitised, fenced snippets."""
from __future__ import annotations

import logging

from agent.travel.workers.common import feedback_for
from agent.travel.workers.estimates import EST_HOTEL
from prompt_library import travel_prompts as P
from schemas import HotelList, HotelOption, TripRequest
from security.injection import wrap_untrusted

log = logging.getLogger("travel.workers.hotel")


def _estimated_hotels(stars: int, dest: str) -> list[dict]:
    s = stars or 3
    return [HotelOption(name=f"Typical {s}-star hotel in {dest}", stars=s, price_per_night_usd=EST_HOTEL[s],
                        source="estimate").model_dump()]


def hotel_worker(state: dict, deps) -> dict:
    req = TripRequest.model_validate(state["request"])
    vals = state["resolved"]["values"]
    stars, level = vals.get("hotel_stars", 3), vals.get("budget_level", "mid")
    results = deps.web_search(f"best {stars} star hotels in {req.destination} {level} prices per night")
    warns: list[str] = []
    hotels: list[dict] = []
    if results:
        try:
            data = wrap_untrusted([(r["url"] or "web", f'{r["title"]}. {r["content"]}') for r in results])
            user = (f"Traveller wants {stars}-star, {level} budget in {req.destination}.\n"
                    f"{('Fix this: ' + feedback_for(state, 'hotel')) if feedback_for(state, 'hotel') else ''}\n{data}")
            parsed = deps.llm.structured(HotelList, P.system(P.WORKER_HOTELS, deps.settings.canary), user)
            allowed = {r["url"] for r in results if r["url"]}
            for h in parsed.hotels[:6]:
                h.url = h.url if h.url in allowed else None
                hotels.append(h.model_dump())
        except Exception:
            log.exception("hotel extraction failed")
            warns.append("Hotel extraction failed; showing estimates.")
    if not hotels:
        hotels = _estimated_hotels(stars, req.destination or "destination")
        warns.append("No live hotel data: hotel price is an estimate.")
    return {"draft": {"hotels": hotels}, "warnings": warns}
