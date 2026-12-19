"""Graph state and runtime dependencies."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Callable, TypedDict

from config.settings import Settings
from memory.store import UserStore
from utils.llm_client import LLM

WORKERS = ["flight", "hotel", "places"]


def _merge(a: dict | None, b: dict | None) -> dict:
    return {**(a or {}), **(b or {})}


def _concat(a: list | None, b: list | None) -> list:
    return (a or []) + (b or [])


class State(TypedDict, total=False):
    user_id: str
    persist: bool                           # False for guests: no profile read, no memory write
    raw_input: str
    status: str
    answer: str
    request: dict
    profile: dict
    recent_trips: list
    resolved: dict
    missing: list
    ask_rounds: int
    to_run: list
    draft: Annotated[dict, _merge]          # workers write disjoint keys; merged
    warnings: Annotated[list, _concat]
    feedback: dict                          # reviewer/user feedback per worker
    review: dict
    review_round: int
    judge: dict
    judge_round: int
    judge_retry: bool
    edit_rounds: int
    approval_note: str
    decision: str
    final: str
    destination_options: list               # Destination Scout's ideas, until the user picks one
    budget_fit: dict                        # outcome of the budget gate (within / adjusted / shortened / over_accepted)
    plan_data: dict                         # structured twin of `final`, guarded, for the UI


@dataclass
class Deps:
    """Everything the graph needs from the outside world: swap any of it in tests."""
    settings: Settings
    llm: LLM
    judge_llm: LLM
    store: UserStore
    flight_search: Callable
    web_search: Callable
    current_weather: Callable | None = None      # optional live-conditions lookup
    image_search: Callable | None = None         # optional licensed-photo lookup (None = plans without photos)
    hotel_search: Callable | None = None         # optional live hotel prices (None = web search + extraction)
