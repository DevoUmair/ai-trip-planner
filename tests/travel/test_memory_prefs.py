from memory.preferences import coerce_answers, resolve
from schemas import Preferences, TripRequest


def _trip(season="summer", stars=5, level="mid", cabin="economy"):
    return {"destination": "X", "days": 3, "season": season, "hotel_stars": stars, "budget_level": level,
            "cabin": cabin, "total_usd": 1000}


def test_inference_needs_evidence_and_never_overwrites_explicit(store, user, settings):
    store.record_trip(user, _trip())
    assert "hotel_stars" not in store.get_preferences(user)            # 1 trip is not enough
    store.record_trip(user, _trip())
    p = store.get_preferences(user)
    assert p["hotel_stars"]["value"] == 5 and p["hotel_stars"]["source"] == "inferred"
    store.set_explicit(user, Preferences(hotel_stars=4))
    store.record_trip(user, _trip())
    assert store.get_preferences(user)["hotel_stars"] == {**store.get_preferences(user)["hotel_stars"], "value": 4, "source": "explicit"}


def test_mixed_history_is_not_inferred(store, user):
    for s in ("summer", "winter", "spring"):
        store.record_trip(user, _trip(season=s))
    assert "season" not in store.get_preferences(user)


def test_only_missing_fields_are_asked(store, user, settings):
    req = TripRequest(destination="Pakistan", days=5)
    r = resolve(store.get_preferences(user), req, settings)
    assert set(r.missing) == {"home_airport", "hotel_stars", "budget_level", "season", "cabin"}
    store.set_explicit(user, Preferences(home_airport="KHI", hotel_stars=5, season="summer"))
    r = resolve(store.get_preferences(user), req, settings)
    assert set(r.missing) == {"budget_level", "cabin"}


def test_fully_known_profile_asks_nothing_and_request_wins(store, full_profile, settings):
    req = TripRequest(destination="Pakistan", days=5, overrides=Preferences(budget_level="budget"))
    r = resolve(store.get_preferences(full_profile), req, settings)
    assert r.missing == [] and r.values["budget_level"] == "budget" and r.sources["budget_level"] == "request"
    assert r.conflicts[0]["field"] == "budget_level" and r.conflicts[0]["stored"] == "mid"


def test_missing_trip_essentials_are_asked(store, full_profile, settings):
    r = resolve(store.get_preferences(full_profile), TripRequest(), settings)
    assert r.missing == ["destination", "days"]


def test_user_isolation_and_delete(store, user):
    other = store.create_user("b@example.com", "x")
    store.set_explicit(user, Preferences(hotel_stars=5))
    store.record_trip(user, _trip())
    assert store.get_preferences(other) == {} and store.list_trips(other) == []
    store.delete_user_data(user)
    assert store.get_preferences(user) == {} and store.list_trips(user) == []


def test_answer_coercion():
    ok, bad = coerce_answers({"hotel_stars": "5 star", "season": "Fall", "cabin": "business class", "days": "7 days",
                              "budget_level": "banana"})
    assert ok["hotel_stars"] == 5 and ok["season"] == "autumn" and ok["days"] == 7 and ok["cabin"] == "business" and "budget_level" in bad
