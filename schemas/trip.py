"""The structured reading of a user's trip message."""
from __future__ import annotations

import re

from pydantic import BaseModel, Field, field_validator, model_validator

from schemas.preferences import Preferences


_VAGUE = re.compile(r"^(any|anywhere|somewhere|some|surprise me|not sure|you (choose|decide|pick))\b|^any ?(country|place|where)", re.I)
_THEMES = {"safari", "beach", "beaches", "hill country", "mountains", "desert", "island", "islands", "city break", "multi country"}


def is_vague_place(text: str | None) -> bool:
    """'any country', 'anywhere', or a theme such as 'safari': not a real destination."""
    t = (text or "").strip().lower()
    return bool(t) and (bool(_VAGUE.match(t)) or t in _THEMES)


class TripRequest(BaseModel):
    """Structured reading of the user's free-text message."""

    in_scope: bool = Field(True, description="False if the message is not a travel/flight planning request")
    destination: str | None = Field(None, description="City or country the user wants to visit")
    origin: str | None = Field(None, description="Departure city/country if the user stated one")
    days: int | None = Field(None, ge=1, le=60)
    start_date: str | None = Field(None, description="ISO date YYYY-MM-DD if stated")
    interests: list[str] = Field(default_factory=list, description="Trip themes the user asked for, e.g. safari, beach, food")
    destination_flexible: bool = Field(False, description="True if the user wants us to choose ('any country', 'anywhere')")
    gateway: str | None = Field(None, description="Arrival city, set when the destination was chosen from options")
    travelers: int = Field(1, ge=1, le=9)
    budget_total_usd: float | None = Field(None, gt=0)
    overrides: Preferences = Field(default_factory=Preferences,
                                   description="Preferences the user stated explicitly in THIS message")

    @field_validator("start_date", mode="before")
    @classmethod
    def _date(cls, v):
        return v if v and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)) else None

    @field_validator("interests", mode="before")
    @classmethod
    def _interests(cls, v):
        items = [v] if isinstance(v, str) else (v or [])
        clean = [re.sub(r"[^\w\s\-]", "", str(x)).strip().lower()[:30] for x in items]
        return [c for c in dict.fromkeys(clean) if c][:5]

    @model_validator(mode="after")
    def _vague_destination(self):
        if is_vague_place(self.destination):
            if self.destination.strip().lower() in _THEMES:
                self.interests = self._interests([*self.interests, self.destination])
            self.destination, self.destination_flexible = None, True
        return self

    @field_validator("destination", "origin", "gateway", mode="before")
    @classmethod
    def _place(cls, v):
        if v is None:
            return None
        v = re.sub(r"[^\w\s,.\-']", "", str(v)).strip()[:60]
        return v or None
