"""The structured reading of a user's trip message."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator

from schemas.preferences import Preferences


class TripRequest(BaseModel):
    """Structured reading of the user's free-text message."""

    in_scope: bool = Field(True, description="False if the message is not a travel/flight planning request")
    destination: str | None = Field(None, description="City or country the user wants to visit")
    origin: str | None = Field(None, description="Departure city/country if the user stated one")
    days: int | None = Field(None, ge=1, le=60)
    start_date: str | None = Field(None, description="ISO date YYYY-MM-DD if stated")
    travelers: int = Field(1, ge=1, le=9)
    budget_total_usd: float | None = Field(None, gt=0)
    overrides: Preferences = Field(default_factory=Preferences,
                                   description="Preferences the user stated explicitly in THIS message")

    @field_validator("start_date", mode="before")
    @classmethod
    def _date(cls, v):
        return v if v and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)) else None

    @field_validator("destination", "origin", mode="before")
    @classmethod
    def _place(cls, v):
        if v is None:
            return None
        v = re.sub(r"[^\w\s,.\-']", "", str(v)).strip()[:60]
        return v or None
