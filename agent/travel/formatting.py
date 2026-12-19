"""Render the final plan as Markdown with provenance for every personalised choice."""
from __future__ import annotations

from agent.travel.state import State
from config.settings import get_settings
from schemas import FlightOption, HotelOption, TripRequest


def _fit_lines(fit: dict | None, b: dict) -> list[str]:
    if not fit or fit.get("status") == "within" or not b.get("cap_usd"):
        return []
    cap = f"${fit['cap']:,.0f}"
    if fit["status"] == "over_accepted":
        return [f"- _You chose to go ${fit['over_by']:,.0f} over your {cap} budget._"] + [f"- _{c}_" for c in fit.get("changes", [])]
    head = "Adjusted to fit your " + cap + " budget:" if fit["status"] == "adjusted" else f"Shortened to fit your {cap} budget:"
    return [f"- _{head}_"] + [f"  - {c}" for c in fit.get("changes", [])]


def _warnings(state: State) -> list[str]:
    """De-duplicated; only the latest review summary is kept."""
    items = list(dict.fromkeys(state.get("warnings") or []))
    reviews = [w for w in items if w.startswith("Some automated review checks")]
    return [w for w in items if w not in reviews[:-1]]


def compose_plan(state: State) -> tuple[str, set[str]]:
    req = TripRequest.model_validate(state["request"])
    res, d = state["resolved"], state.get("draft") or {}
    tag = {"request": "this request", "explicit": "your profile", "inferred": "learned from your past trips",
           "budget": "adjusted to fit your budget"}
    prof = ", ".join(f"{k.replace('_', ' ')}: **{v}** ({tag[res['sources'][k]]})" for k, v in res["values"].items())
    urls: set[str] = set(d.get("source_urls", []))
    L = [f"# {req.days}-day trip to {req.destination}", f"_Personalised using: {prof or 'defaults'}_", "", "## Flights"]
    for f in [FlightOption.model_validate(x) for x in d.get("flights", [])][:4]:
        price = f"${f.price_usd:,.0f}" if f.price_usd is not None else "price n/a"
        tagx = " (estimate)" if f.source == "estimate" else " round trip" if f.round_trip else ""
        L.append(f"- {f.airline} {f.flight_number or ''} {f.origin}->{f.destination} · {f.cabin} · {price}{tagx} · {f.depart or ''}")
    L += ["", "## Hotels"]
    for h in [HotelOption.model_validate(x) for x in d.get("hotels", [])][:4]:
        st = f"{h.stars}★ " if h.stars else ""
        pr = f"~${h.price_per_night_usd:,.0f}/night" if h.price_per_night_usd else "price n/a"
        link = f" ({h.url})" if h.url else ""
        if h.url:
            urls.add(h.url)
        pick = " **← selected**" if h.name == ((d.get("budget") or {}).get("selected_hotel")) else ""
        L.append(f"- {st}{h.name} · {pr}{' (estimate)' if h.source == 'estimate' else ''}{link}{pick}")
    pl = d.get("places") or {}
    if pl.get("places") or pl.get("weather_note") or d.get("current_weather"):
        L += ["", "## Destination"]
        if pl.get("places"):
            L.append("**Highlights:** " + " · ".join(pl["places"][:8]))
        if pl.get("weather_note"):
            L.append(f"**Season:** {pl['weather_note']}")
        if cw := d.get("current_weather"):
            L.append(f"**Right now (live):** {cw['temp_c']}°C, {cw['description']}")
        urls.update(u for u in pl.get("urls", []) if u)
    b = d.get("budget")
    if b:
        L += ["", "## Budget (USD)", f"- Flights: ${b['flights_usd']:,.0f}", f"- Hotels: ${b['hotels_usd']:,.0f}",
              f"- Daily spend: ${b['daily_spend_usd']:,.0f}", f"- **Total: ${b['total_usd']:,.0f}**"]
        if b["estimated_parts"]:
            L.append(f"- _Estimated parts: {', '.join(b['estimated_parts'])}_")
        L += _fit_lines(state.get("budget_fit"), b)
    L += ["", "## Itinerary", d.get("itinerary", "")]
    warns = _warnings(state)
    if warns:
        L += ["", "## Notes"] + [f"- {w}" for w in warns]
    company = get_settings().brand_company
    L += ["", f"_Prices are indicative. Final quotes, availability, visas and inclusions are confirmed by the {company} team before you book._"]
    return "\n".join(L), urls


def _credits(media: dict) -> list[dict]:
    """Providers of the photos actually used in this plan (shown in the footer)."""
    imgs = [media.get("hero"), *(media.get("days") or {}).values(), *(media.get("gallery") or [])]
    seen = {i["provider"]: {"provider": i["provider"], "provider_url": i["provider_url"]} for i in imgs if i}
    return list(seen.values())


def build_plan_data(state: State) -> dict:
    """Structured plan for the UI (same facts as the Markdown, plus itinerary days and photos)."""
    req = TripRequest.model_validate(state["request"])
    res, d = state["resolved"], state.get("draft") or {}
    budget = d.get("budget") or {}
    media = d.get("media") or {}
    day_imgs = media.get("days") or {}
    days = [{**day, "image": day_imgs.get(str(day["day"]))} for day in d.get("itinerary_days", [])]
    hotels = [{**h, "selected": h["name"] == budget.get("selected_hotel")} for h in d.get("hotels", [])[:4]]
    any_image = bool(media.get("hero") or day_imgs or media.get("gallery"))
    return {
        "title": f"{req.days}-day trip to {req.destination}",
        "destination": req.destination, "days_count": req.days, "travelers": req.travelers,
        "route": f"{d.get('origin_iata', '')} \u2192 {d.get('dest_iata', '')}" if d.get("origin_iata") else "",
        "depart_date": d.get("depart_date"),
        "persona": [{"field": k, "value": v, "source": res["sources"][k]} for k, v in res["values"].items()],
        "flights": d.get("flights", [])[:4], "hotels": hotels,
        "places": d.get("places") or {}, "current_weather": d.get("current_weather"),
        "budget": budget, "budget_fit": state.get("budget_fit"), "itinerary_days": days, "tips": d.get("tips", []),
        "hero": media.get("hero"), "gallery": media.get("gallery") or [],
        "credits": _credits(media) if any_image else [],
        "warnings": _warnings(state),
        "disclaimer": (f"Prices are indicative. Final quotes, availability, visas and inclusions are confirmed by the "
                       f"{get_settings().brand_company} team before you book."),
    }
