"""Worker outputs: flights, hotels, places, budget."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class FlightOption(BaseModel):
    airline: str = "Unknown"
    flight_number: str | None = None
    origin: str
    destination: str
    depart: str | None = None
    arrive: str | None = None
    stops: int | None = None
    cabin: str = "economy"
    price_usd: float | None = None
    round_trip: bool = False
    source: Literal["serpapi", "amadeus", "aviationstack", "estimate"] = "estimate"


class HotelOption(BaseModel):
    name: str
    stars: int | None = Field(None, ge=1, le=5)
    price_per_night_usd: float | None = Field(None, ge=0)
    area: str | None = None
    url: str | None = None
    source: Literal["serpapi", "web", "estimate"] = "web"
    in_destination: bool = Field(True, description="False if this hotel is not located in the requested destination")


class DayPlan(BaseModel):
    """One day of the itinerary. Structured so each day can carry its own photo and card."""

    day: int = Field(ge=1, le=60)
    title: str = Field(description="Short theme for the day, e.g. 'Old city and street food'")
    highlight: str = Field(description="The day's main attraction/area: a real place name taken from the facts")
    morning: str
    afternoon: str
    evening: str
    meals: str = Field("", description="Where/what to eat, matching the traveller's diet")
    transport: str = Field("", description="How to get around that day")


class ItineraryPlan(BaseModel):
    days: list[DayPlan]
    tips: list[str] = Field(default_factory=list, description="3-5 short practical travel tips")


class HotelList(BaseModel):
    hotels: list[HotelOption] = Field(default_factory=list)


class PlacesInfo(BaseModel):
    places: list[str] = Field(default_factory=list, description="Notable attractions, max 8")
    weather_note: str = Field("", description="Weather/season note for the requested season")
    urls: list[str] = Field(default_factory=list)


class DestinationIdea(BaseModel):
    name: str = Field(description="Country, or region for a very large country")
    country: str = ""
    gateway_city: str = Field(description="Main arrival city with an international airport")
    why: str = Field("", description="One sentence: why it fits this traveller")
    best_months: str = ""


class DestinationIdeas(BaseModel):
    ideas: list[DestinationIdea] = Field(default_factory=list)


class Budget(BaseModel):
    flights_usd: float
    hotels_usd: float
    daily_spend_usd: float
    total_usd: float
    cap_usd: float | None = None
    estimated_parts: list[str] = Field(default_factory=list)
    selected_hotel: str | None = None
    nightly_usd: float | None = None
