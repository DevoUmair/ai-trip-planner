"""Stage 3 - quality control: reviewer (manager) loop and LLM-as-judge."""
from __future__ import annotations

from typing import Any

from agent.travel.review import run_judge, run_review
from agent.travel.state import Deps, State


def make_quality_nodes(deps: Deps) -> dict:
    s = deps.settings

    def reviewer(state: State):
        issues = run_review(state, deps)
        rr = state.get("review_round", 0) + 1
        fb: dict[str, str] = {}
        for i in issues:
            fb[i.worker] = (fb.get(i.worker, "") + " " + i.problem).strip()
        out: dict[str, Any] = {"review": {"approved": not issues, "issues": [i.model_dump() for i in issues]},
                               "review_round": rr, "feedback": fb}
        if issues and rr > s.max_review_rounds:
            out["warnings"] = ["Some automated review checks could not be fully resolved: "
                               + "; ".join(i.problem for i in issues[:3])]
        return out

    def route_review(state: State):
        issues = state["review"]["issues"]
        return "manager" if issues and state["review_round"] <= s.max_review_rounds else "judge"

    def judge(state: State):
        r = run_judge(state, deps)
        jr = state.get("judge_round", 0)
        retry = (not r["passed"]) and (not r["unverified"]) and jr < s.max_judge_rounds
        out: dict[str, Any] = {"judge": r, "judge_round": jr + (1 if retry else 0), "judge_retry": retry}
        if not r["passed"] and not retry:
            out["warnings"] = [("Automated quality check unavailable." if r["unverified"]
                                else f"Automated quality score {r['overall']}/10 is below target; please review carefully.")]
        return out

    def route_judge(state: State):
        return "synthesize" if state.get("judge_retry") else "media"

    return {"nodes": {"reviewer": reviewer, "judge": judge},
            "routes": {"route_review": route_review, "route_judge": route_judge}}
