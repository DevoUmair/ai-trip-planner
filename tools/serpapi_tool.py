"""Live flight and hotel prices from SerpApi (Google Flights / Google Hotels).

Every function returns [] when there is no key or the call fails, so callers fall back to labelled estimates.
SerpApi only takes the key as a query parameter, so request URLs and httpx exception texts are never logged.
"""
from __future__ import annotations

import logging
import time
from datetime import date

import httpx

from config.settings import Settings
from schemas import FlightOption, HotelOption
from security.injection import sanitize_untrusted
from tools.resilience import TTLCache

log = logging.getLogger("travel.tools.serpapi")
logging.getLogger("httpx").setLevel(logging.WARNING)      # its INFO lines print full URLs, API keys included

_URL = "https://serpapi.com/search.json"
_CABIN = {"economy": 1, "premium_economy": 2, "business": 3, "first": 4}
_HOTEL_CLASS = {2: "2,3", 3: "3,4", 4: "4,5", 5: "5"}
_cache = TTLCache(ttl=3 * 3600)                           # searches are a metered monthly quota


class SerpApiError(RuntimeError):
    """A failed search. The message is safe to log."""


def _get(api_key: str, params: dict, attempts: int = 3) -> dict:
    key = tuple(sorted(params.items()))
    if (hit := _cache.get(key)) is not None:
        return hit
    reason = ""
    for attempt in range(attempts):
        try:
            r = httpx.get(_URL, params={**params, "api_key": api_key}, timeout=45)
        except httpx.HTTPError as e:
            reason = type(e).__name__
        else:
            if r.status_code == 200:
                data = r.json()
                _cache.set(key, data)
                return data
            reason = f"HTTP {r.status_code}"
            if r.status_code < 500:                       # bad key or quota used up: retrying cannot help
                break
        if attempt + 1 < attempts:
            time.sleep(0.8 * (attempt + 1))
    raise SerpApiError(f"SerpApi {params.get('engine')} search failed ({reason})")


def _https(url) -> str | None:
    return url if isinstance(url, str) and url.startswith("https://") else None


def search_flights(settings: Settings, origin: str, destination: str, depart: date, return_date: date | None,
                   cabin: str, adults: int) -> list[FlightOption]:
    """Cheapest first. Prices are the total for all adults (the whole round trip when `return_date` is given)."""
    params = {"engine": "google_flights", "departure_id": origin, "arrival_id": destination,
              "outbound_date": depart.isoformat(), "type": 1 if return_date else 2, "currency": "USD",
              "adults": adults, "travel_class": _CABIN.get(cabin, 1)}
    if return_date:
        params["return_date"] = return_date.isoformat()
    data = _get(settings.serp_api_key, params)
    out = []
    for offer in (data.get("best_flights") or []) + (data.get("other_flights") or []):
        legs, price = offer.get("flights") or [], offer.get("price")
        if not legs or not price:
            continue
        airlines = list(dict.fromkeys(sanitize_untrusted(str(leg.get("airline") or "Unknown"), 40) for leg in legs))
        first, last = legs[0].get("departure_airport") or {}, legs[-1].get("arrival_airport") or {}
        out.append(FlightOption(
            airline=" + ".join(airlines), flight_number=sanitize_untrusted(str(legs[0].get("flight_number") or ""), 12),
            origin=first.get("id") or origin, destination=last.get("id") or destination,
            depart=first.get("time"), arrive=last.get("time"), stops=len(legs) - 1, cabin=cabin,
            price_usd=float(price), round_trip=return_date is not None, source="serpapi"))
    return sorted(out, key=lambda f: f.price_usd)[:5]


def make_hotel_search(settings: Settings):
    """-> search(place, check_in, check_out, stars, adults) -> list[HotelOption], or None when there is no key."""
    if not settings.serp_api_key:
        return None

    def search(place: str, check_in: date, check_out: date, stars: int, adults: int) -> list[HotelOption]:
        params = {"engine": "google_hotels", "q": f"hotels in {place}", "check_in_date": check_in.isoformat(),
                  "check_out_date": check_out.isoformat(), "adults": adults, "currency": "USD"}
        if stars in _HOTEL_CLASS:
            params["hotel_class"] = _HOTEL_CLASS[stars]
        try:
            data = _get(settings.serp_api_key, params)
        except SerpApiError as e:
            log.warning("%s", e)
            return []
        out = []
        for p in data.get("properties") or []:
            nightly = (p.get("rate_per_night") or {}).get("extracted_lowest")
            star = p.get("extracted_hotel_class")
            if p.get("type") != "hotel" or not nightly or star not in (1, 2, 3, 4, 5) or not p.get("name"):
                continue                                  # holiday rentals and unrated or unpriced listings
            out.append(HotelOption(name=sanitize_untrusted(str(p["name"]), 100), stars=star,
                                   price_per_night_usd=float(nightly), url=_https(p.get("link")), source="serpapi"))
            if len(out) == 6:
                break
        return out

    return search
