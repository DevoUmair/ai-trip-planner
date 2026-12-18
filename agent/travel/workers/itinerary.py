"""Itinerary writer: structured days (for rich cards + photos) rendered to Markdown (for review, print, WhatsApp)."""
from __future__ import annotations

from agent.travel.workers.common import feedback_for
from agent.travel.workers.facts import facts_block
from prompt_library import travel_prompts as P
from schemas import ItineraryPlan, TripRequest
from security.injection import sanitize_untrusted, wrap_user


def render_itinerary_md(days: list[dict], tips: list[str]) -> str:
    out: list[str] = []
    for d in days:
        out.append(f"### Day {d['day']} - {d['title']}")
        out.append(f"- **Morning:** {d['morning']}")
        out.append(f"- **Afternoon:** {d['afternoon']}")
        out.append(f"- **Evening:** {d['evening']}")
        if d.get("meals"):
            out.append(f"- **Meals:** {d['meals']}")
        if d.get("transport"):
            out.append(f"- **Getting around:** {d['transport']}")
        out.append("")
    if tips:
        out.append("### Travel tips")
        out += [f"- {t}" for t in tips]
    return "\n".join(out).strip()


def _clip(text: str, n: int) -> str:
    return sanitize_untrusted(text or "", n)


def itinerary_worker(state: dict, deps) -> dict:
    """-> {"itinerary": markdown, "itinerary_days": [DayPlan dicts], "tips": [...]}"""
    req = TripRequest.model_validate(state["request"])
    vals = state["resolved"]["values"]
    fb = []
    if feedback_for(state, "itinerary"):
        fb.append(feedback_for(state, "itinerary"))
    if (state.get("judge_round") or 0) > 0 and (state.get("judge") or {}).get("feedback"):
        fb.append(sanitize_untrusted(state["judge"]["feedback"], 400))
    user = (f"Traveller profile: {vals}\n{facts_block(state)}\n"
            f"Original request (data):\n{wrap_user(state.get('raw_input', ''))}\n"
            + (f"Feedback to fix: {' | '.join(fb)}\n" if fb else ""))
    plan = deps.llm.structured(ItineraryPlan, P.system(P.WORKER_ITINERARY, deps.settings.canary), user)
    # Normalise: model order wins, numbering is forced to 1..N, extras beyond the trip length are dropped, text is clipped.
    days = []
    for i, d in enumerate(plan.days[: req.days or len(plan.days)], start=1):
        days.append({"day": i, "title": _clip(d.title, 80), "highlight": _clip(d.highlight, 80),
                     "morning": _clip(d.morning, 500), "afternoon": _clip(d.afternoon, 500), "evening": _clip(d.evening, 500),
                     "meals": _clip(d.meals, 300), "transport": _clip(d.transport, 200)})
    tips = [_clip(t, 200) for t in plan.tips[:5] if t.strip()]
    return {"itinerary": render_itinerary_md(days, tips), "itinerary_days": days, "tips": tips}
