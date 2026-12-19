"""Resolve what we know about the traveller and work out the *minimum* we still need to ask.

Priority: this request  >  explicit profile  >  inferred profile (confident enough)  >  unknown.
Only fields that end up unknown are ever asked. If the profile already covers everything
(explicit or inferred), the user is asked nothing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from config.settings import Settings
from schemas import CORE_PREF_FIELDS, Preferences, TripRequest

QUESTIONS = {
    "destination": "Where would you like to travel to? (or say 'anywhere')",
    "days": "How many days is the trip?",
    "home_airport": "Which airport (3-letter code or city) will you depart from?",
    "hotel_stars": "What hotel star rating do you prefer (1-5)?",
    "budget_level": "What's your budget level: budget, mid or luxury?",
    "season": "Which season do you prefer to travel in: summer, winter, spring or autumn?",
    "cabin": "Which flight cabin do you prefer: economy, premium economy, business or first?",
}
TRIP_FIELDS = ["destination", "days"]


@dataclass
class Resolved:
    values: dict = field(default_factory=dict)       # field -> value actually used
    sources: dict = field(default_factory=dict)      # field -> 'request'|'explicit'|'inferred'
    missing: list = field(default_factory=list)      # fields still unknown (trip + prefs)
    conflicts: list = field(default_factory=list)    # request differs from stored value

    def to_dict(self) -> dict:
        return {"values": self.values, "sources": self.sources, "missing": self.missing,
                "conflicts": self.conflicts}


def resolve(profile: dict[str, dict], request: TripRequest, settings: Settings) -> Resolved:
    res = Resolved()
    req = request.overrides.known()
    for f in CORE_PREF_FIELDS + ["daily_budget_usd", "travel_style", "diet"]:
        stored = profile.get(f)
        usable = stored and (stored["source"] == "explicit" or stored["confidence"] >= settings.infer_min_share)
        if f in req:
            res.values[f], res.sources[f] = req[f], "request"
            if usable and stored["value"] != req[f]:
                res.conflicts.append({"field": f, "requested": req[f], "stored": stored["value"],
                                      "stored_source": stored["source"]})
        elif usable:
            res.values[f], res.sources[f] = stored["value"], stored["source"]
    # An origin named in the message doubles as a departure hint (resolved to IATA later by the flight worker).
    res.missing = [f for f in TRIP_FIELDS if not getattr(request, f)]
    if request.destination_flexible or request.interests:        # the Destination Scout will propose places
        res.missing = [f for f in res.missing if f != "destination"]
    for f in CORE_PREF_FIELDS:
        if f == "home_airport" and request.origin:
            continue
        if f not in res.values:
            res.missing.append(f)
    return res


def coerce_answers(answers: dict, airport_resolver=None) -> tuple[dict, dict]:
    """Validate user answers for missing fields. Returns (accepted, rejected_fields->reason)."""
    accepted: dict = {}
    rejected: dict = {}
    for f, raw in (answers or {}).items():
        raw = str(raw).strip()[:80]
        if f == "destination":
            (accepted if raw else rejected)[f] = raw or "empty"
        elif f == "days":
            try:
                d = int("".join(ch for ch in raw if ch.isdigit()) or "x")
                if 1 <= d <= 60:
                    accepted[f] = d
                else:
                    rejected[f] = "must be 1-60"
            except ValueError:
                rejected[f] = "not a number"
        elif f in CORE_PREF_FIELDS:
            val = raw
            if f == "home_airport" and airport_resolver:
                val = airport_resolver(raw) or raw
            parsed = Preferences.model_validate({f: val}).known().get(f)
            if parsed is None:
                rejected[f] = "unrecognised value"
            else:
                accepted[f] = parsed
    return accepted, rejected
