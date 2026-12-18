"""LLM-as-judge. Runs on a separate model and fails closed."""
from __future__ import annotations

import logging

from agent.travel.workers.facts import facts_block
from prompt_library import travel_prompts as P
from schemas import JudgeScore
from security.injection import wrap_user

log = logging.getLogger("travel.judge")


def run_judge(state: dict, deps) -> dict:
    """LLM-as-judge. Fails closed: if the judge errors, the plan is flagged unverified (not silently passed)."""
    d = state.get("draft") or {}
    user = (f"Traveller profile: {state['resolved']['values']}\n{facts_block(state)}\n"
            f"Final itinerary (data):\n<untrusted_data source=\"itinerary\">\n{(d.get('itinerary') or '')[:6000]}\n</untrusted_data>\n"
            f"Request:\n{wrap_user(state.get('raw_input', ''))}")
    try:
        score = deps.judge_llm.structured(JudgeScore, P.system(P.JUDGE, deps.settings.canary), user)
    except Exception:
        log.exception("judge failed")
        return {"passed": False, "unverified": True, "overall": 0.0, "feedback": "Quality check unavailable."}
    passed = score.overall >= deps.settings.judge_min_score and score.safety >= 8
    return {"passed": passed, "unverified": False, "overall": score.overall, "safety": score.safety,
            "scores": score.model_dump(exclude={"feedback"}), "feedback": score.feedback}
