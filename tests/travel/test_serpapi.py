"""Live prices: SerpApi parsing, fallbacks, key safety, and how the budget uses them (no network)."""
import logging
from dataclasses import replace
from datetime import date

import httpx
import pytest

from agent.travel.workers.budget import compute_budget
from agent.travel.workers.hotel import hotel_worker
from tests.travel.test_budget import MSG
from schemas import FlightOption, HotelOption, TripRequest
from tools import serpapi_tool
from tools.flight_search_tool import make_flight_search

KEY = "secret-serp-key"
FLIGHTS = {"best_flights": [{"price": 913, "flights": [
    {"airline": "SriLankan", "flight_number": "UL 406", "departure_airport": {"id": "CMB", "time": "2027-06-15 07:35"},
     "arrival_airport": {"id": "BKK"}},
    {"airline": "Kenya Airways", "flight_number": "KQ 887", "departure_airport": {"id": "BKK"},
     "arrival_airport": {"id": "NBO", "time": "2027-06-16 05:00"}}]}],
    "other_flights": [{"price": 728, "flights": [{"airline": "Gulf Air", "flight_number": "GF 145",
                                                  "departure_airport": {"id": "CMB"}, "arrival_airport": {"id": "NBO"}}]}]}
HOTELS = {"properties": [
    {"type": "vacation rental", "name": "Flat", "extracted_hotel_class": None, "rate_per_night": {"extracted_lowest": 12}},
    {"type": "hotel", "name": "Grand", "extracted_hotel_class": 4, "rate_per_night": {"extracted_lowest": 92},
     "link": "https://grand.example/"},
    {"type": "hotel", "name": "Plain HTTP", "extracted_hotel_class": 4, "rate_per_night": {"extracted_lowest": 55},
     "link": "http://plain.example/"},
    {"type": "hotel", "name": "No price", "extracted_hotel_class": 4}]}


@pytest.fixture
def serp(monkeypatch, settings):
    serpapi_tool._cache.data.clear()
    monkeypatch.setattr(serpapi_tool.time, "sleep", lambda s: None)
    calls, replies = [], []

    def get(url, params=None, timeout=None):
        calls.append(params)
        status, body = replies.pop(0) if len(replies) > 1 else replies[0]
        return httpx.Response(status, json=body)
    monkeypatch.setattr(serpapi_tool.httpx, "get", get)
    return replace(settings, serp_api_key=KEY, aviationstack_api_key=None), calls, replies


def test_live_fares_are_cheapest_first_and_round_trip(serp):
    settings, calls, replies = serp
    replies.append((200, FLIGHTS))
    opts, warns = make_flight_search(settings)("CMB", "NBO", date(2031, 6, 15), "business", 2, date(2031, 6, 23))
    assert [f.price_usd for f in opts] == [728, 913] and not warns
    assert opts[1].airline == "SriLankan + Kenya Airways" and opts[1].stops == 1
    assert all(f.source == "serpapi" and f.round_trip and f.cabin == "business" for f in opts)
    assert calls[0]["travel_class"] == 3 and calls[0]["adults"] == 2 and calls[0]["return_date"] == "2031-06-23"


@pytest.mark.parametrize("status,attempts", [(503, 3), (401, 1)])
def test_failure_falls_back_to_estimate_without_logging_the_key(serp, caplog, status, attempts):
    settings, calls, replies = serp
    replies.append((status, {"error": "nope"}))
    with caplog.at_level(logging.DEBUG, logger="travel"):
        opts, warns = make_flight_search(settings)("CMB", "NBO", date(2031, 7, status % 28 + 1))
    assert opts[0].source == "estimate" and warns and len(calls) == attempts
    assert KEY not in caplog.text and KEY not in " ".join(warns)


def test_hotels_skip_rentals_unpriced_and_non_https_links(serp):
    settings, calls, replies = serp
    replies.append((200, HOTELS))
    search = serpapi_tool.make_hotel_search(settings)
    hotels = search("Nairobi, Kenya", date(2031, 6, 15), date(2031, 6, 23), 4, 2)
    assert [(h.name, h.url) for h in hotels] == [("Grand", "https://grand.example/"), ("Plain HTTP", None)]
    assert calls[0]["hotel_class"] == "4,5"
    search("Nairobi, Kenya", date(2031, 6, 15), date(2031, 6, 23), 4, 2)
    assert len(calls) == 1                                        # cached: the quota is monthly


def test_worker_uses_live_hotels_without_web_search_or_llm(service, web):
    live = [HotelOption(name="Grand", stars=4, price_per_night_usd=92, source="serpapi")]
    service.deps.hotel_search = lambda *a: live
    state = {"request": TripRequest(destination="Kenya", days=8).model_dump(),
             "resolved": {"values": {"hotel_stars": 4, "season": "summer"}}}
    out = hotel_worker(state, service.deps)
    assert out["draft"]["hotels"][0]["name"] == "Grand" and not web.calls
    service.deps.hotel_search = lambda *a: []                     # nothing live: the old path still works
    assert hotel_worker(state, service.deps)["draft"]["hotels"] and web.calls


def test_budget_ignores_live_prices_from_another_class():
    state = {"request": TripRequest(destination="Kenya", days=2).model_dump(),
             "resolved": {"values": {}},
             "draft": {"dest_iata": "NBO", "hotel_search_stars": 5,
                       "flights": [FlightOption(origin="CMB", destination="NBO", price_usd=4000, cabin="business",
                                                source="serpapi").model_dump()],
                       "hotels": [HotelOption(name="Palace", stars=5, price_per_night_usd=300, source="serpapi").model_dump()]}}
    live = compute_budget(state, {"cabin": "business", "hotel_stars": 5, "budget_level": "mid"})
    assert live["flights_usd"] == 4000 and live["hotels_usd"] == 600 and "flights" not in live["estimated_parts"]
    cheaper = compute_budget(state, {"cabin": "economy", "hotel_stars": 3, "budget_level": "mid"})
    assert cheaper["flights_usd"] < 4000 and cheaper["hotels_usd"] < 600
    assert {"flights", "hotels"} <= set(cheaper["estimated_parts"])


def test_budget_gate_searches_again_for_a_cheaper_hotel_class(service, full_profile):
    asked = []

    def hotels(place, check_in, check_out, stars, adults):
        asked.append(stars)
        return [HotelOption(name=f"Live {stars}", stars=stars, price_per_night_usd=40 * stars, source="serpapi")]
    service.deps.hotel_search = hotels
    out = service.start(full_profile, MSG.format(1500))              # lowering the hotel class alone makes it fit
    data = out["interrupt"]["data"]
    assert asked[0] == 5 and asked[-1] < 5 and data["budget_fit"]["status"] == "adjusted"
    assert data["hotels"][0]["name"] == f"Live {asked[-1]}" and data["budget"]["total_usd"] <= 1500
