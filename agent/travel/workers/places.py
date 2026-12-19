"""Places & weather worker."""
from __future__ import annotations

import logging

from agent.travel.workers.common import feedback_for
from prompt_library import travel_prompts as P
from schemas import PlacesInfo, TripRequest
from security.injection import wrap_untrusted

log = logging.getLogger("travel.workers.places")


def places_worker(state: dict, deps) -> dict:
    req = TripRequest.model_validate(state["request"])
    season = state["resolved"]["values"].get("season", "any season")
    themes = " ".join(req.interests)
    results = deps.web_search(f"top {themes} attractions and weather in {req.destination} in {season}".replace("  ", " "))
    warns: list[str] = []
    info = PlacesInfo()
    if results:
        try:
            data = wrap_untrusted([(r["url"] or "web", f'{r["title"]}. {r["content"]}') for r in results])
            user = (f"Destination: {req.destination}. Preferred season: {season}."
                    f"{(' Interests: ' + themes + ' (prioritise these).') if themes else ''}\n"
                    f"{('Fix this: ' + feedback_for(state, 'places')) if feedback_for(state, 'places') else ''}\n{data}")
            info = deps.llm.structured(PlacesInfo, P.system(P.WORKER_PLACES, deps.settings.canary), user)
            allowed = {r["url"] for r in results if r["url"]}
            info.urls = [u for u in info.urls if u in allowed]
        except Exception:
            log.exception("places extraction failed")
            warns.append("Could not extract attractions from web data.")
    if not info.places:
        warns.append("No live attraction data; the itinerary will use general suggestions only.")
    draft = {"places": info.model_dump(), "source_urls": [r["url"] for r in results if r["url"]]}
    if deps.current_weather and req.destination:
        try:
            if now := deps.current_weather(req.destination):
                draft["current_weather"] = now
        except Exception:
            log.info("current weather skipped")
    return {"draft": draft, "warnings": warns}
