"""Compact facts block handed to the itinerary writer, reviewer and judge."""
from __future__ import annotations

from schemas import TripRequest
from security.injection import sanitize_untrusted


def facts_block(state: dict) -> str:
    """Compact, trusted-structure facts handed to the itinerary writer, reviewer and judge."""
    req = TripRequest.model_validate(state["request"])
    d = state.get("draft") or {}
    lines = [f"destination: {req.destination}", f"days: {req.days}", f"travelers: {req.travelers}",
             f"interests: {', '.join(req.interests) or 'none stated'}",
             f"arrival_city: {req.gateway or 'not set'}", f"depart_date: {d.get('depart_date')}", f"route: {d.get('origin_iata')} -> {d.get('dest_iata')}"]
    for f in d.get("flights", [])[:3]:
        lines.append(f"flight: {f['airline']} {f.get('flight_number') or ''} cabin={f['cabin']} stops={f.get('stops')} "
                     f"price_usd={f.get('price_usd')} source={f['source']}")
    for h in d.get("hotels", [])[:4]:
        lines.append(f"hotel: {h['name']} stars={h.get('stars')} nightly_usd={h.get('price_per_night_usd')} source={h['source']}")
    pl = d.get("places") or {}
    lines.append("attractions: " + "; ".join(sanitize_untrusted(p, 80) for p in pl.get("places", [])))
    lines.append("weather_note: " + sanitize_untrusted(pl.get("weather_note", ""), 200))
    if cw := d.get("current_weather"):
        lines.append(f"current_conditions_now (live, not for travel dates): {cw['temp_c']}C {sanitize_untrusted(cw['description'], 40)}")
    if d.get("budget"):
        b = d["budget"]
        lines.append(f"budget_usd: flights={b['flights_usd']} hotels={b['hotels_usd']} daily={b['daily_spend_usd']} "
                     f"total={b['total_usd']} cap={b.get('cap_usd')} estimated={b['estimated_parts']}")
        if b.get("selected_hotel"):
            lines.append(f"selected_hotel: {b['selected_hotel']} (nightly_usd={b.get('nightly_usd')}) <- the budget is priced on this hotel")
    return "<facts>\n" + "\n".join(lines) + "\n</facts>"
