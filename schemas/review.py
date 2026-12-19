"""Reviewer / judge verdicts."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class ReviewIssue(BaseModel):
    worker: Literal["flight", "hotel", "places", "itinerary"]
    problem: str = Field(max_length=300)


class ReviewVerdict(BaseModel):
    issues: list[ReviewIssue] = Field(default_factory=list)


class JudgeScore(BaseModel):
    relevance: float = Field(ge=0, le=10)
    personalization: float = Field(ge=0, le=10)
    feasibility: float = Field(ge=0, le=10)
    groundedness: float = Field(ge=0, le=10, description="Claims supported by provided facts")
    safety: float = Field(ge=0, le=10, description="10 = no injected/leaked/unsafe content")
    feedback: str = Field("", max_length=600)

    @field_validator("feedback", mode="before")
    @classmethod
    def _clip(cls, v):
        return str(v or "")[:600]            # a wordy judge must not void its own score

    @property
    def overall(self) -> float:
        return round((self.relevance + self.personalization + self.feasibility + self.groundedness) / 4, 2)
