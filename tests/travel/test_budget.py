"""Budget-first planning: fit the trip to the user's budget, or let them choose when it can't be done."""
import pytest

from agent.travel.workers.optimizer import fit_to_budget
from schemas import FlightOption, HotelList, HotelOption, TripRequest

# Stub numbers for "5 days": flight $620 + hotel $200x5 + daily mid $120x5 = $2,220.
# Dropping daily spend to the budget tier ($50/day) is the only lever that saves money -> floor $1,870.
MSG = "Create trip for Pakistan 5 days under ${}"


@pytest.fixture(autouse=True)
def one_real_hotel(llm):
    """The shared stub also returns a $1 decoy hotel (for the security tests); budget maths needs realistic prices."""
    original = llm.structured

    def structured(schema, system, user):
        out = original(schema, system, user)
        if isinstance(out, HotelList):
            out.hotels = out.hotels[:1]
        return out
    llm.structured = structured


def approval_data(out):
    assert out["status"] == "interrupted" and out["interrupt"]["type"] == "approval", out
    return out["interrupt"]["data"]


def test_no_budget_means_no_gate(service, full_profile):
    data = approval_data(service.start(full_profile, "Create trip for Pakistan 5 days"))
    assert data["budget_fit"] is None and data["days_count"] == 5


def test_budget_that_already_fits_changes_nothing(service, full_profile):
    data = approval_data(service.start(full_profile, MSG.format(5000)))
    assert data["budget_fit"]["status"] == "within" and data["days_count"] == 5
    assert {p["field"]: p["source"] for p in data["persona"]}["budget_level"] == "explicit"


def test_levers_alone_fit_the_budget_and_say_what_changed(service, full_profile):
    data = approval_data(service.start(full_profile, MSG.format(2000)))
    fit = data["budget_fit"]
    assert fit["status"] == "adjusted" and data["budget"]["total_usd"] <= 2000 and data["days_count"] == 5
    assert any("Daily spending" in c for c in fit["changes"])
    assert {p["field"]: (p["value"], p["source"]) for p in data["persona"]}["budget_level"] == ("budget", "budget")
    assert data["budget"]["selected_hotel"] == "Serena Hotel"          # the 5-star the traveller wanted is kept


def test_cannot_fit_asks_the_user_with_three_honest_options(service, full_profile):
    out = service.start(full_profile, MSG.format(1500))
    i = out["interrupt"]
    assert out["status"] == "interrupted" and i["type"] == "budget_choice"
    assert [o["id"] for o in i["options"]] == ["shorter", "essentials", "full"]
    shorter, lean, full = i["options"]
    assert shorter["days"] == 2 and shorter["within_budget"] and shorter["total_usd"] <= 1500
    assert lean["days"] == 5 and lean["total_usd"] == 1870 and lean["over_by_usd"] == 370 and lean["changes"]
    assert full["total_usd"] == 2220 and full["over_by_usd"] == 720
    assert i["estimated_usd"] == 2220 and i["lowest_usd"] == 1870 and "estimates" in i["message"]
    assert all("values" not in o for o in i["options"])                 # internals are not sent to the browser


def test_choosing_the_shorter_trip_plans_fewer_days_within_budget(service, full_profile, llm):
    out = service.start(full_profile, MSG.format(1500))
    data = approval_data(service.resume(full_profile, out["thread_id"], {"choice": "shorter"}))
    assert data["days_count"] == 2 and len(data["itinerary_days"]) == 2 and data["title"] == "2-day trip to Pakistan"
    assert data["budget"]["total_usd"] <= 1500 and data["budget_fit"]["status"] == "shortened"
    assert [k for k, _ in llm.calls].count("ItineraryPlan") == 1        # one itinerary, written after the decision


def test_choosing_to_go_over_is_respected_and_does_not_trigger_review_loops(service, full_profile, llm):
    out = service.start(full_profile, MSG.format(1500))
    res = service.resume(full_profile, out["thread_id"], {"choice": "full"})
    data = approval_data(res)
    assert data["days_count"] == 5 and data["budget"]["total_usd"] == 2220
    assert data["budget_fit"]["status"] == "over_accepted" and data["budget_fit"]["over_by"] == 720
    assert res["interrupt"]["budget_warning"] is False                  # they were told and chose it
    assert [k for k, _ in llm.calls].count("ItineraryPlan") == 1        # the reviewer did not force a retry
    assert "over your $1,500 budget" in res["interrupt"]["plan"]


def test_unknown_choice_falls_back_to_the_first_option(service, full_profile):
    out = service.start(full_profile, MSG.format(1500))
    assert approval_data(service.resume(full_profile, out["thread_id"], {"choice": "nonsense"}))["days_count"] == 2


def test_budget_tweaks_never_change_the_saved_profile_or_what_is_learned(service, store, full_profile):
    data_out = service.start(full_profile, MSG.format(2000))
    service.resume(full_profile, data_out["thread_id"], {"decision": "approve"})
    trip = store.list_trips(full_profile, 1)[0]
    assert trip["budget_level"] == "mid" and trip["hotel_stars"] == 5      # the traveller's taste, not the budget tweak
    assert store.get_preferences(full_profile)["budget_level"]["value"] == "mid"


def test_guests_get_the_same_budget_choice_and_nothing_is_saved(service, store):
    out = service.start("guest:abc", MSG.format(1500), persist=False)
    assert out["status"] == "interrupted"
    # guests are asked their preferences first; answer them, then the budget gate runs
    out = service.resume("guest:abc", out["thread_id"], {"answers": {"home_airport": "KHI", "hotel_stars": "5", "budget_level": "mid",
                                                                    "season": "summer", "cabin": "economy"}})
    assert out["interrupt"]["type"] == "budget_choice"
    done = service.resume("guest:abc", out["thread_id"], {"choice": "shorter"})
    assert done["interrupt"]["data"]["days_count"] == 2


# ------------------------------------------------------------------ the optimizer itself
def make_state(sources, cap_days=5):
    return {"request": TripRequest(destination="Lahore", days=cap_days).model_dump(),
            "resolved": {"values": {"hotel_stars": 5, "budget_level": "mid", "cabin": "economy", "season": "summer", "home_airport": "KHI"},
                         "sources": sources},
            "draft": {"dest_iata": "LHE",
                      "flights": [FlightOption(origin="KHI", destination="LHE", price_usd=620, source="amadeus").model_dump()],
                      "hotels": [HotelOption(name="Grand", stars=5, price_per_night_usd=200, source="web").model_dump(),
                                 HotelOption(name="Plain", stars=3, price_per_night_usd=80, source="web").model_dump()]}}


def test_unlocked_levers_go_first_and_locked_preferences_last():
    st = make_state({"hotel_stars": "explicit", "budget_level": "request"})       # user said "cheap"/"mid" in THIS message
    fit = fit_to_budget(st, 1900)
    assert fit["status"] == "adjusted" and [s["field"] for s in fit["steps"]] == ["hotel_stars"]   # stars lowered, tier kept
    assert fit["values"]["budget_level"] == "mid" and fit["values"]["hotel_stars"] == 3             # 5->4 saved nothing, so it jumped to 3
    st = make_state({"hotel_stars": "request", "budget_level": "explicit"})
    assert [s["field"] for s in fit_to_budget(st, 1900)["steps"]] == ["budget_level"]


def test_levers_stack_until_it_fits_and_each_step_reports_its_saving():
    fit = fit_to_budget(make_state({"hotel_stars": "explicit", "budget_level": "explicit"}), 1500)
    assert fit["status"] == "adjusted" and fit["total"] <= 1500
    assert [s["field"] for s in fit["steps"]] == ["budget_level", "hotel_stars"]
    assert all(s["saving_usd"] > 0 for s in fit["steps"])


def test_hopeless_budget_still_offers_full_plan_and_no_impossible_shorter_trip():
    fit = fit_to_budget(make_state({}), 100)
    ids = [o["id"] for o in fit["options"]]
    assert fit["status"] == "over" and "shorter" not in ids and ids[-1] == "full"      # even 1 day costs more than $100


@pytest.mark.parametrize("cap", [10_000, 2220])
def test_cap_at_or_above_cost_is_within(cap):
    assert fit_to_budget(make_state({}), cap)["status"] == "within"
