"""Media worker: licensed photos for the destination and each day's highlight (never generated, always credited)."""
from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor

from schemas import TripRequest

log = logging.getLogger("travel.workers.media")
MAX_DAY_IMAGES = 8
MAX_GALLERY = 3
LODGING = re.compile(r"\b(hotel|lodge|resort|camp|guest ?house|hostel|inn|suites?)\b", re.I)


def media_worker(state: dict, deps) -> dict:
    """-> {"draft": {"media": {"hero": img|None, "days": {n: img}, "gallery": [img]}}, "warnings": [...]}.
    Only place names leave the system. Failures degrade to 'no photo', never to an error."""
    if not deps.image_search:
        return {}
    req = TripRequest.model_validate(state["request"])
    d = state.get("draft") or {}
    dest = req.destination or ""
    queries: dict[str, str] = {"hero": f"{dest} {req.interests[0]}" if req.interests else f"{dest} landscape"}
    seen = {queries["hero"].lower()}
    for day in (d.get("itinerary_days") or [])[:MAX_DAY_IMAGES]:
        if LODGING.search(day["highlight"]):
            continue                                        # a search result would pose as that specific hotel
        q = f"{day['highlight']} {dest}".strip()
        queries[f"day{day['day']}"] = q
        seen.add(q.lower())
    gallery_keys = []
    for i, place in enumerate((d.get("places") or {}).get("places", [])):
        q = f"{place} {dest}".strip()
        if q.lower() not in seen and len(gallery_keys) < MAX_GALLERY:
            queries[f"g{i}"] = q
            seen.add(q.lower())
            gallery_keys.append(f"g{i}")

    def fetch(item):
        key, q = item
        try:
            return key, deps.image_search(q)
        except Exception:
            log.info("image lookup failed for %s", key)
            return key, None

    with ThreadPoolExecutor(max_workers=4) as pool:
        found = dict(pool.map(fetch, queries.items()))

    used: set[str] = set()

    def unique(img):           # never show the same photo twice in one plan
        if img and img["url"] not in used:
            used.add(img["url"])
            return img
        return None

    media = {"hero": unique(found.get("hero")),
             "days": {k[3:]: im for k, v in found.items() if k.startswith("day") and (im := unique(v))},
             "gallery": [im for k in gallery_keys if (im := unique(found.get(k)))]}
    n_found = (1 if media["hero"] else 0) + len(media["days"]) + len(media["gallery"])
    warns = [] if n_found else ["Photos are unavailable right now; the plan is shown without them."]
    return {"draft": {"media": media}, "warnings": warns}
