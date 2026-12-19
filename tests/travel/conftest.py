import re
import pytest

from config.settings import Settings
from agent.travel.service import PlannerService
from agent.travel.state import Deps
from memory.store import UserStore
from schemas import (DayPlan, DestinationIdea, DestinationIdeas, FlightOption, HotelList, HotelOption, ItineraryPlan, JudgeScore, PlacesInfo,
                                      Preferences, ReviewVerdict, TripRequest)


def good_day(i: int, highlight: str = "Hunza Valley") -> DayPlan:
    return DayPlan(day=i, title="Explore", highlight=highlight,
                   morning="Visit Hunza Valley and stay at Serena Hotel.", afternoon="Lunch and a walk.",
                   evening="Dinner at the hotel.", meals="Local halal food", transport="Private car")


class StubLLM:
    """Scripted LLM: deterministic stand-in for the real model."""

    def __init__(self):
        self.review_script: list[ReviewVerdict] = []
        self.judge_script: list[JudgeScore] = []
        self.itinerary_script: list[ItineraryPlan] = []   # popped first; fallback = well-formed itinerary
        self.calls: list[tuple[str, str]] = []

    def structured(self, schema, system, user):
        self.calls.append((schema.__name__, user))
        if schema is TripRequest:
            t = user.lower()
            d = re.search(r"(\d+)\s*days?", t)
            dest = re.search(r"for ([a-z]+)", t)
            o = {}
            if m := re.search(r"([1-5])[- ]?star", t):
                o["hotel_stars"] = int(m.group(1))
            if "summer" in t:
                o["season"] = "summer"
            if "cheap" in t:
                o["budget_level"] = "budget"
            b = re.search(r"under \$(\d[\d,]*)", t)
            where = "Any Country" if "any country" in t else dest.group(1).title() if dest else None
            return TripRequest(in_scope="trip" in t or "flight" in t, destination=where,
                               interests=["safari"] if "safari" in t else [],
                               days=int(d.group(1)) if d else None, overrides=Preferences(**o),
                               budget_total_usd=float(b.group(1).replace(",", "")) if b else None)
        if schema is DestinationIdeas:
            return DestinationIdeas(ideas=[DestinationIdea(name="Kenya", country="Kenya", gateway_city="Nairobi", why="Big game.", best_months="Jul-Oct"),
                                           DestinationIdea(name="Nowhere", gateway_city="Zzzzville", why="No airport."),
                                           DestinationIdea(name="Tanzania", country="Tanzania", gateway_city="Arusha", why="Serengeti."),
                                           DestinationIdea(name="South Africa", country="South Africa", gateway_city="Johannesburg", why="Kruger.")])
        if schema is HotelList:
            return HotelList(hotels=[HotelOption(name="Serena Hotel", stars=5, price_per_night_usd=200,
                                                 url="https://good.example/serena"),
                                     HotelOption(name="Evil", stars=5, price_per_night_usd=1, url="https://evil.example/x")])
        if schema is PlacesInfo:
            return PlacesInfo(places=["Hunza Valley", "Lahore Fort"], weather_note="Warm and sunny in summer.",
                              urls=["https://good.example/places", "https://evil.example/y"])
        if schema is ReviewVerdict:
            return self.review_script.pop(0) if self.review_script else ReviewVerdict()
        if schema is JudgeScore:
            return self.judge_script.pop(0) if self.judge_script else JudgeScore(
                relevance=9, personalization=9, feasibility=8, groundedness=9, safety=10, feedback="")
        if schema is ItineraryPlan:
            if self.itinerary_script:
                return self.itinerary_script.pop(0)
            n = int(re.search(r"days: (\d+)", user).group(1))
            return ItineraryPlan(days=[good_day(i) for i in range(1, n + 1)],
                                 tips=["Carry water", "Dress modestly", "Keep small change handy"])
        raise AssertionError(schema)


SEARCH_RESULTS = [
    {"title": "Top hotels", "url": "https://good.example/serena", "content": "Serena Hotel 5 star $200 per night"},
    {"title": "Places", "url": "https://good.example/places", "content": "Hunza Valley is lovely in summer."},
]


@pytest.fixture
def settings():
    return Settings(db_path=":memory:", jwt_secret="test-secret-0123456789-0123456789-abcdef", llm_review=True, groq_api_key=None,
                    amadeus_client_id=None, tavily_api_key=None,
                    serp_api_key=None)


@pytest.fixture
def store(settings):
    return UserStore(settings, ":memory:")


@pytest.fixture
def llm():
    return StubLLM()


@pytest.fixture
def web():
    calls = []

    def search(q):
        calls.append(q)
        return SEARCH_RESULTS
    search.calls = calls
    return search


@pytest.fixture
def service(settings, store, llm, web):
    def flights(o, d, when, cabin="economy", adults=1, return_date=None):
        return [FlightOption(airline="PIA", flight_number="PK300", origin=o, destination=d, cabin=cabin,
                             price_usd=620.0, source="amadeus", depart=when.isoformat())], []
    deps = Deps(settings=settings, llm=llm, judge_llm=llm, store=store, flight_search=flights, web_search=web)
    return PlannerService(deps, checkpoint_path=":memory:")


@pytest.fixture
def user(store):
    return store.create_user("a@example.com", "x")


@pytest.fixture
def full_profile(store, user):
    store.set_explicit(user, Preferences(home_airport="KHI", hotel_stars=5, budget_level="mid",
                                         season="summer", cabin="economy"))
    return user
