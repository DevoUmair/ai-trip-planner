"""Flight search: SerpApi (live fares) -> Amadeus -> AviationStack (live schedules, no price) -> estimate.

Always returns normalised FlightOption objects; never raises into the graph.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, timedelta

import airportsdata
import httpx

from config.settings import Settings
from schemas import FlightOption
from tools.resilience import TTLCache, retry
from tools.serpapi_tool import SerpApiError, search_flights

_AIRPORTS = airportsdata.load("IATA")
_cache = TTLCache(ttl=600)
log = logging.getLogger("travel.tools.flights")

# Country / region -> best international gateway(s)
COUNTRY_HUBS = {
    "pakistan": ["ISB", "LHE", "KHI"], "india": ["DEL", "BOM"], "bangladesh": ["DAC"], "japan": ["NRT", "HND"],
    "uae": ["DXB"], "dubai": ["DXB"], "united arab emirates": ["DXB"], "turkey": ["IST"], "turkiye": ["IST"],
    "united kingdom": ["LHR"], "uk": ["LHR"], "england": ["LHR"], "france": ["CDG"], "germany": ["FRA"],
    "italy": ["FCO"], "spain": ["MAD"], "usa": ["JFK"], "united states": ["JFK"], "canada": ["YYZ"],
    "australia": ["SYD"], "thailand": ["BKK"], "malaysia": ["KUL"], "singapore": ["SIN"], "indonesia": ["CGK"],
    "saudi arabia": ["JED", "RUH"], "qatar": ["DOH"], "egypt": ["CAI"], "maldives": ["MLE"], "nepal": ["KTM"],
    "sri lanka": ["CMB"], "china": ["PEK", "PVG"], "south korea": ["ICN"], "switzerland": ["ZRH"],
    "netherlands": ["AMS"], "greece": ["ATH"], "azerbaijan": ["GYD"], "uzbekistan": ["TAS"],
    "kenya": ["NBO"], "tanzania": ["JRO", "DAR"], "south africa": ["JNB", "CPT"], "botswana": ["MUB", "GBE"],
    "namibia": ["WDH"], "zambia": ["LUN"], "uganda": ["EBB"], "rwanda": ["KGL"], "zimbabwe": ["VFA"],
    "peru": ["LIM"], "vietnam": ["SGN", "HAN"], "cambodia": ["KTI"], "morocco": ["RAK"], "new zealand": ["AKL"],
    "iceland": ["KEF"], "jordan": ["AMM"], "mauritius": ["MRU"], "portugal": ["LIS"], "mexico": ["MEX"],
    "brazil": ["GRU"], "philippines": ["MNL"],
}
EST_FARE = {"economy": 450.0, "premium_economy": 800.0, "business": 1800.0, "first": 3500.0}
_AMADEUS_CABIN = {"economy": "ECONOMY", "premium_economy": "PREMIUM_ECONOMY", "business": "BUSINESS", "first": "FIRST"}


def resolve_iata(text: str | None) -> str | None:
    """'KHI' | 'Karachi' | 'Pakistan' -> IATA code (best effort)."""
    if not text:
        return None
    t = text.strip()
    if re.fullmatch(r"[A-Za-z]{3}", t) and t.upper() in _AIRPORTS:
        return t.upper()
    low = t.lower()
    if hub := next((c for c in COUNTRY_HUBS.get(low, []) if c in _AIRPORTS), None):
        return hub
    best, best_score = None, 0
    for code, a in _AIRPORTS.items():
        city, name = (a.get("city") or "").lower(), (a.get("name") or "").lower()
        score = 100 if city == low else 60 if low in city else 0
        if score and "international" in name:
            score += 20
        if score > best_score:
            best, best_score = code, score
    return best


def pick_departure_date(season: str | None, start_date: str | None, today: date | None = None) -> date:
    """Explicit date wins; otherwise the next mid-month date in the preferred (northern-hemisphere) season."""
    today = today or date.today()
    if start_date:
        try:
            d = date.fromisoformat(start_date)
            if d >= today:
                return d
        except ValueError:
            pass
    month = {"summer": 6, "winter": 12, "spring": 3, "autumn": 10}.get(season or "", None)
    if month is None:
        return today + timedelta(days=45)
    d = date(today.year, month, 15)
    if d <= today + timedelta(days=7):
        d = date(today.year + 1, month, 15)
    return d


def make_flight_search(settings: Settings):
    token = {"v": None, "exp": 0.0}

    @retry(times=2, exceptions=(httpx.HTTPError,))
    def _amadeus_token() -> str:
        if token["v"] and time.time() < token["exp"] - 30:
            return token["v"]
        r = httpx.post(f"{settings.amadeus_base_url}/v1/security/oauth2/token", timeout=20,
                       data={"grant_type": "client_credentials", "client_id": settings.amadeus_client_id,
                             "client_secret": settings.amadeus_client_secret})
        r.raise_for_status()
        j = r.json()
        token["v"], token["exp"] = j["access_token"], time.time() + int(j.get("expires_in", 1700))
        return token["v"]

    @retry(times=1, exceptions=(httpx.HTTPError,))
    def _amadeus(o: str, d: str, when: date, cabin: str, adults: int) -> list[FlightOption]:
        r = httpx.get(f"{settings.amadeus_base_url}/v2/shopping/flight-offers", timeout=30,
                      headers={"Authorization": f"Bearer {_amadeus_token()}"},
                      params={"originLocationCode": o, "destinationLocationCode": d,
                              "departureDate": when.isoformat(), "adults": adults, "max": 5,
                              "travelClass": _AMADEUS_CABIN.get(cabin, "ECONOMY"), "currencyCode": "USD"})
        r.raise_for_status()
        out = []
        for offer in r.json().get("data", [])[:5]:
            seg = offer["itineraries"][0]["segments"]
            out.append(FlightOption(
                airline=seg[0].get("carrierCode", "Unknown"), flight_number=f'{seg[0].get("carrierCode","")}{seg[0].get("number","")}',
                origin=seg[0]["departure"]["iataCode"], destination=seg[-1]["arrival"]["iataCode"],
                depart=seg[0]["departure"].get("at"), arrive=seg[-1]["arrival"].get("at"),
                stops=len(seg) - 1, cabin=cabin, price_usd=float(offer["price"]["grandTotal"]), source="amadeus"))
        return out

    @retry(times=1, exceptions=(httpx.HTTPError,))
    def _aviationstack(o: str, d: str, cabin: str) -> list[FlightOption]:
        r = httpx.get("http://api.aviationstack.com/v1/flights", timeout=25,
                      params={"access_key": settings.aviationstack_api_key, "dep_iata": o, "arr_iata": d, "limit": 5})
        r.raise_for_status()
        out = []
        for f in r.json().get("data", []) or []:
            out.append(FlightOption(
                airline=(f.get("airline") or {}).get("name") or "Unknown", flight_number=(f.get("flight") or {}).get("iata"),
                origin=o, destination=d, depart=(f.get("departure") or {}).get("scheduled"),
                arrive=(f.get("arrival") or {}).get("scheduled"), cabin=cabin, price_usd=None, source="aviationstack"))
        return out

    def search(origin: str, destination: str, when: date, cabin: str = "economy", adults: int = 1,
               return_date: date | None = None) -> tuple[list[FlightOption], list[str]]:
        """-> (options, warnings)"""
        key = (origin, destination, when.isoformat(), cabin, adults, return_date)
        if (hit := _cache.get(key)) is not None:
            return hit
        warnings: list[str] = []
        opts: list[FlightOption] = []
        if settings.serp_api_key:
            try:
                opts = search_flights(settings, origin, destination, when, return_date, cabin, adults)
            except SerpApiError as e:
                log.warning("%s", e)
                warnings.append("Live fare search failed; showing fallback data.")
        if not opts and settings.amadeus_client_id and settings.amadeus_client_secret:
            try:
                opts = _amadeus(origin, destination, when, cabin, adults)
            except Exception:
                warnings.append("Live fare search (Amadeus) failed; showing fallback data.")
        if not opts and settings.aviationstack_api_key:
            try:
                opts = _aviationstack(origin, destination, cabin)
                if opts:
                    warnings.append("Schedules are live but carry no fare data; prices are estimates.")
            except Exception:
                warnings.append("Live schedule lookup (AviationStack) failed.")
        if not opts:
            opts = [FlightOption(airline="Typical carriers", origin=origin, destination=destination,
                                 depart=when.isoformat(), cabin=cabin, price_usd=EST_FARE.get(cabin, 450.0) * adults,
                                 source="estimate")]
            warnings.append("No live flight data available: fare shown is a rough estimate.")
        result = (opts, warnings)
        _cache.set(key, result)
        return result

    return search
