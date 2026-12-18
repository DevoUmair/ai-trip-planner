"""Budget optimizer: the "optimizer" half of an evaluator-optimizer loop for money.

Evaluator  = compute_budget (deterministic arithmetic, no LLM).
Optimizer  = apply cost levers one at a time, cheapest-to-the-traveller first, until the plan fits the user's budget.

Levers, in order: daily-spend tier -> hotel stars -> flight cabin. Anything the user stated in THIS message is a
"locked" preference and is touched last. Cutting days is never automatic: if the levers cannot fit the budget the user
is shown options and chooses (see budget_gate). Nothing here is invented: every number comes from compute_budget.
"""
from __future__ import annotations

from agent.travel.workers.budget import compute_budget
from schemas import TripRequest

LEVERS = ("budget_level", "hotel_stars", "cabin")
MIN_STARS = 2
_TIER_DOWN = {"luxury": "mid", "mid": "budget"}
_LABEL = {"budget_level": "daily spending", "hotel_stars": "hotel class", "cabin": "flight cabin"}


def _step_down(field: str, value):
    """Next cheaper value for a lever, or None when it can't go lower."""
    if field == "budget_level":
        return _TIER_DOWN.get(value)
    if field == "hotel_stars":
        return value - 1 if isinstance(value, int) and value > MIN_STARS else None
    if field == "cabin":
        return "economy" if value and value != "economy" else None
    return None


def _pretty(field: str, value) -> str:
    return f"{value}-star" if field == "hotel_stars" else str(value).replace("_", " ")


def _total(state: dict, values: dict, days: int) -> float:
    return compute_budget(state, values, days)["total_usd"]


def _lower(state: dict, values: dict, days: int, cap: float | None, locked: set[str]) -> tuple[dict, float, list[dict]]:
    """Walk the levers (unlocked first) until the total fits `cap` or nothing is left to lower.
    -> (values, total, steps). cap=None lowers everything possible (the cheapest plan: the 'floor')."""
    order = sorted(LEVERS, key=lambda f: f in locked)               # stable: unlocked first
    cur, steps = dict(values), []
    total = _total(state, cur, days)
    moved = True
    while moved and (cap is None or total > cap):
        moved = False
        for f in order:
            nxt, t = cur.get(f), total
            while (nxt := _step_down(f, nxt)) is not None:          # skip steps that save nothing (e.g. 5 to 4 stars, same hotel)
                t = _total(state, {**cur, f: nxt}, days)
                if t < total:
                    break
            else:
                continue                                            # this lever has nothing left to give
            steps.append({"field": f, "from": cur.get(f), "to": nxt, "saving_usd": round(total - t, 2),
                          "text": f"{_LABEL[f].capitalize()}: {_pretty(f, cur.get(f))} to {_pretty(f, nxt)} (saves about ${total - t:,.0f})"})
            cur, total, moved = {**cur, f: nxt}, t, True
            break                                                   # restart: exhaust the first lever before the next
    return cur, total, steps


def fit_to_budget(state: dict, cap: float) -> dict:
    """-> {"status": "within"|"adjusted"|"over", "base_total", "values", "total", "steps", "options"}.

    within   : already under the cap, nothing changes.
    adjusted : levers alone fit it (same days); `values` are the adjusted preferences.
    over     : cannot fit without cutting days; `options` holds what the user can choose between."""
    req = TripRequest.model_validate(state["request"])
    res = state["resolved"]
    days = req.days or 1
    vals = dict(res["values"])
    locked = {f for f, src in (res.get("sources") or {}).items() if src == "request"}
    base = _total(state, vals, days)
    out = {"status": "within", "cap": cap, "base_total": round(base, 2), "values": vals, "total": round(base, 2),
           "steps": [], "options": []}
    if base <= cap:
        return out
    cur, total, steps = _lower(state, vals, days, cap, locked)
    if total <= cap:
        return {**out, "status": "adjusted", "values": cur, "total": round(total, 2), "steps": steps}

    floor_vals, floor_total, floor_steps = _lower(state, vals, days, None, locked)
    options: list[dict] = []
    # A: keep the style, cut days (first with the traveller's own preferences, then with the cheapest ones)
    for tries, label_steps in ((vals, []), (floor_vals, floor_steps)):
        shorter = next((d for d in range(days - 1, 0, -1) if _total(state, tries, d) <= cap), None)
        if shorter:
            options.append({"id": "shorter", "label": f"A {shorter}-day trip that fits your budget", "days": shorter,
                            "values": tries, "total_usd": round(_total(state, tries, shorter), 2), "within_budget": True,
                            "changes": [s["text"] for s in label_steps]})
            break
    # B: keep the days, go as lean as possible (only offered if it differs from the full plan)
    if floor_steps and round(floor_total, 2) < round(base, 2):
        options.append({"id": "essentials", "label": f"Keep {days} days, essentials only", "days": days, "values": floor_vals,
                        "total_usd": round(floor_total, 2), "within_budget": floor_total <= cap,
                        "over_by_usd": round(max(0.0, floor_total - cap), 2), "changes": [s["text"] for s in floor_steps]})
    # C: the plan as asked, with the budget it really needs
    options.append({"id": "full", "label": f"Your full {days}-day plan as asked", "days": days, "values": vals,
                    "total_usd": round(base, 2), "within_budget": False, "over_by_usd": round(base - cap, 2), "changes": []})
    return {**out, "status": "over", "floor_total": round(floor_total, 2), "options": options}
