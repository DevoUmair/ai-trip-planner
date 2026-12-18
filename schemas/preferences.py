from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

BudgetLevel = Literal["budget", "mid", "luxury"]
Season = Literal["summer", "winter", "spring", "autumn"]
Cabin = Literal["economy", "premium_economy", "business", "first"]

# Preference fields the planner needs. Only the ones still unknown after merging
# request + profile are ever asked of the user.
CORE_PREF_FIELDS = ["home_airport", "hotel_stars", "budget_level", "season", "cabin"]
OPTIONAL_PREF_FIELDS = ["daily_budget_usd", "travel_style", "diet"]
ALL_PREF_FIELDS = CORE_PREF_FIELDS + OPTIONAL_PREF_FIELDS

_BUDGET_SYNONYMS = {
    "budget": "budget", "cheap": "budget", "low": "budget", "economy": "budget", "backpacker": "budget",
    "mid": "mid", "medium": "mid", "moderate": "mid", "midrange": "mid", "mid-range": "mid", "standard": "mid",
    "luxury": "luxury", "high": "luxury", "premium": "luxury", "lux": "luxury", "expensive": "luxury",
}
_SEASON_SYNONYMS = {"summer": "summer", "winter": "winter", "spring": "spring",
                    "autumn": "autumn", "fall": "autumn", "monsoon": "summer"}
_CABIN_SYNONYMS = {
    "economy": "economy", "coach": "economy", "eco": "economy",
    "premium economy": "premium_economy", "premium_economy": "premium_economy", "premium": "premium_economy",
    "business": "business", "business class": "business", "economy class": "economy", "biz": "business", "first": "first", "first class": "first",
}


class Preferences(BaseModel):
    """Every field optional: a Preferences object may hold just what is known."""

    home_airport: str | None = Field(None, description="IATA code of the home airport, e.g. KHI")
    hotel_stars: int | None = Field(None, ge=1, le=5)
    budget_level: BudgetLevel | None = None
    season: Season | None = Field(None, description="Preferred travel season")
    cabin: Cabin | None = None
    daily_budget_usd: float | None = Field(None, gt=0, le=100000)
    travel_style: str | None = Field(None, max_length=80)
    diet: str | None = Field(None, max_length=60)

    @field_validator("hotel_stars", mode="before")
    @classmethod
    def _stars(cls, v):
        if v is None or isinstance(v, int):
            return v
        m = re.search(r"[1-5]", str(v))
        return int(m.group()) if m else None

    @field_validator("budget_level", mode="before")
    @classmethod
    def _budget(cls, v):
        return None if v is None else _BUDGET_SYNONYMS.get(str(v).strip().lower())

    @field_validator("season", mode="before")
    @classmethod
    def _season(cls, v):
        return None if v is None else _SEASON_SYNONYMS.get(str(v).strip().lower())

    @field_validator("cabin", mode="before")
    @classmethod
    def _cabin(cls, v):
        return None if v is None else _CABIN_SYNONYMS.get(str(v).strip().lower().replace("-", " "))

    @field_validator("home_airport", mode="before")
    @classmethod
    def _iata(cls, v):
        if v is None:
            return None
        v = str(v).strip().upper()
        return v if re.fullmatch(r"[A-Z]{3}", v) else None

    @field_validator("travel_style", "diet", mode="before")
    @classmethod
    def _text(cls, v):
        if v is None:
            return None
        v = re.sub(r"[^\w\s,\-/&]", "", str(v))[:80].strip()
        return v or None

    def known(self) -> dict:
        return {k: v for k, v in self.model_dump().items() if v is not None}
