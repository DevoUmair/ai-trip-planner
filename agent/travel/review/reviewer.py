"""Review manager: deterministic checks first (cannot hallucinate), then an LLM reviewer."""
from __future__ import annotations

import logging
import re

from agent.travel.workers.facts import facts_block
from prompt_library import travel_prompts as P
from schemas import FlightOption, HotelOption, ReviewIssue, ReviewVerdict, TripRequest
from security.injection import scan_injection, wrap_user

log = logging.getLogger("travel.review")

VIRTUAL = re.compile(r"\b(virtual(ly)?|online (stream|tour)|live ?stream|documentar(y|ies)|video (series|briefing|call))\b", re.I)


def deterministic_review(state: dict) -> list[ReviewIssue]:
    """Cheap, reliable checks first: these never hallucinate."""
    req = TripRequest.model_validate(state["request"])
    vals = state["resolved"]["values"]
    d = state.get("draft") or {}
    issues: list[ReviewIssue] = []

    flights = [FlightOption.model_validate(f) for f in d.get("flights", [])]
    if not flights and d.get("dest_iata"):      # with no airport a re-run cannot succeed (the warning already says so)
        issues.append(ReviewIssue(worker="flight", problem="No flight options were found."))
    elif d.get("origin_iata") and d.get("origin_iata") == d.get("dest_iata"):
        issues.append(ReviewIssue(worker="flight", problem="Origin and destination airports are identical."))

    hotels = [HotelOption.model_validate(h) for h in d.get("hotels", [])]
    want = vals.get("hotel_stars")
    if not hotels:
        issues.append(ReviewIssue(worker="hotel", problem="No hotel options were found."))
    elif want and not any(h.stars is None or h.stars >= want for h in hotels):
        issues.append(ReviewIssue(worker="hotel", problem=f"No hotel with >= {want} stars; traveller requires {want}."))

    text = d.get("itinerary", "") or ""
    days = req.days or 1
    structured = d.get("itinerary_days") or []
    found = {x["day"] for x in structured} or {int(m) for m in re.findall(r"(?im)^#{2,4}\s*day\s*(\d+)", text)}
    for x in structured:
        thin = [k for k in ("highlight", "morning", "afternoon", "evening") if len((x.get(k) or "").strip()) < 3]
        if thin:
            issues.append(ReviewIssue(worker="itinerary", problem=f"Day {x['day']} is missing: {', '.join(thin)}."))
    if found != set(range(1, days + 1)):
        issues.append(ReviewIssue(worker="itinerary",
                                  problem=f"Itinerary must have exactly Day 1..Day {days}; found {sorted(found) or 'none'}."))
    if VIRTUAL.search(text):
        issues.append(ReviewIssue(worker="itinerary", problem="Remove virtual/online activities: the traveller is there in person."))
    if scan_injection(text):
        issues.append(ReviewIssue(worker="itinerary", problem="Itinerary contains instruction-like text; rewrite it as plain travel content."))

    b = d.get("budget") or {}
    accepted = (state.get("budget_fit") or {}).get("status") == "over_accepted"      # user chose to exceed it
    if b.get("cap_usd") and b["total_usd"] > b["cap_usd"] * 1.10 and not accepted:
        issues.append(ReviewIssue(worker="hotel", problem=f"Estimated total ${b['total_usd']} exceeds budget cap ${b['cap_usd']} by >10%; choose cheaper options."))
    return issues


def llm_review(state: dict, deps) -> list[ReviewIssue]:
    d = state.get("draft") or {}
    user = (f"Traveller profile: {state['resolved']['values']}\n{facts_block(state)}\n"
            f"Draft itinerary (data):\n<untrusted_data source=\"itinerary\">\n{(d.get('itinerary') or '')[:6000]}\n</untrusted_data>\n"
            f"Request:\n{wrap_user(state.get('raw_input', ''))}")
    try:
        verdict = deps.llm.structured(ReviewVerdict, P.system(P.REVIEWER, deps.settings.canary), user)
        return verdict.issues[:6]
    except Exception:
        log.exception("LLM review failed; relying on deterministic checks only")
        return []


def run_review(state: dict, deps) -> list[ReviewIssue]:
    issues = deterministic_review(state)
    if deps.settings.llm_review:
        no_airport = not (state.get("draft") or {}).get("dest_iata")
        issues += [i for i in llm_review(state, deps) if not (no_airport and i.worker == "flight")]
    return issues
