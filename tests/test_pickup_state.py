"""Tests for pickup-detection state logic (standalone, no HA needed)."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).parent.parent / "custom_components" / "slp_trash")
)
import pickup_state  # noqa: E402
import schedule  # noqa: E402

THURSDAY = date(2026, 12, 17)
FRIDAY = date(2026, 12, 18)  # garbage + recycling collection day
SATURDAY = date(2026, 12, 19)
NEXT_FRIDAY = date(2026, 12, 25)


def test_mark_on_collection_day_turns_on():
    state = pickup_state.mark_picked_up(
        {},
        "recycling",
        True,
        FRIDAY,
        "2026-12-18T12:02:00-06:00",
        source="camera",
    )
    assert pickup_state.is_picked_up(state, "recycling", FRIDAY)
    assert not pickup_state.is_picked_up(state, "garbage", FRIDAY)
    record = state["recycling"]
    assert record["collection_date"] == "2026-12-18"
    assert record["detected_at"] == "2026-12-18T12:02:00-06:00"
    assert record["source"] == "camera"


def test_auto_reset_next_day_keeps_record():
    state = pickup_state.mark_picked_up(
        {}, "garbage", True, FRIDAY, "2026-12-18T14:34:00-06:00"
    )
    assert pickup_state.is_picked_up(state, "garbage", FRIDAY)
    # Next day and next collection day: off again (auto-reset), but the
    # record survives for last_detected_at.
    assert not pickup_state.is_picked_up(state, "garbage", SATURDAY)
    assert not pickup_state.is_picked_up(state, "garbage", NEXT_FRIDAY)
    assert state["garbage"]["detected_at"] == "2026-12-18T14:34:00-06:00"


def test_explicit_not_picked_up():
    state = pickup_state.mark_picked_up(
        {}, "garbage", False, FRIDAY, "2026-12-18T15:30:00-06:00"
    )
    assert not pickup_state.is_picked_up(state, "garbage", FRIDAY)
    assert state["garbage"]["picked_up"] is False
    # A later positive mark for the same collection wins.
    state = pickup_state.mark_picked_up(
        state, "garbage", True, FRIDAY, "2026-12-18T16:05:00-06:00"
    )
    assert pickup_state.is_picked_up(state, "garbage", FRIDAY)


def test_mark_does_not_mutate_input():
    original = pickup_state.mark_picked_up(
        {}, "garbage", True, FRIDAY, "2026-12-18T14:34:00-06:00"
    )
    pickup_state.mark_picked_up(
        original, "recycling", True, FRIDAY, "2026-12-18T12:02:00-06:00"
    )
    assert "recycling" not in original


def test_reset_one_and_all():
    state = pickup_state.mark_picked_up(
        {}, "garbage", True, FRIDAY, "2026-12-18T14:34:00-06:00"
    )
    state = pickup_state.mark_picked_up(
        state, "recycling", True, FRIDAY, "2026-12-18T12:02:00-06:00"
    )
    one = pickup_state.reset_pickups(state, "garbage")
    assert "garbage" not in one and "recycling" in one
    assert pickup_state.reset_pickups(state) == {}
    assert pickup_state.reset_pickups(state, "recycling") != {}


def test_unknown_waste_type_rejected():
    for fn in (
        lambda: pickup_state.mark_picked_up(
            {}, "organics", True, FRIDAY, "2026-12-18T10:00:00-06:00"
        ),
        lambda: pickup_state.reset_pickups({}, "yard_waste"),
    ):
        try:
            fn()
        except ValueError:
            pass
        else:
            raise AssertionError("expected ValueError")


def test_resolve_collection_date_today_is_pickup_day():
    dates = [FRIDAY, NEXT_FRIDAY]
    assert (
        pickup_state.resolve_collection_date(dates, "garbage", FRIDAY)
        == FRIDAY
    )


def test_resolve_collection_date_late_detection():
    # Marked Saturday morning for Friday's collection: belongs to
    # Friday, so the sensor is already auto-reset but recorded.
    dates = [FRIDAY, NEXT_FRIDAY]
    assert (
        pickup_state.resolve_collection_date(dates, "garbage", SATURDAY)
        == FRIDAY
    )
    # Recycling interval is 14 days: a mark 13 days after the last
    # recycling pickup still belongs to it; on day 14 it does not.
    assert (
        pickup_state.resolve_collection_date(
            [FRIDAY], "recycling", date(2026, 12, 31)
        )
        == FRIDAY
    )
    assert (
        pickup_state.resolve_collection_date(
            [FRIDAY], "recycling", date(2027, 1, 1)
        )
        == date(2027, 1, 1)
    )


def test_resolve_collection_date_no_usable_dates():
    assert (
        pickup_state.resolve_collection_date([], "garbage", SATURDAY)
        == SATURDAY
    )
    # Only future dates known (e.g. past window unavailable): today.
    assert (
        pickup_state.resolve_collection_date(
            [NEXT_FRIDAY], "garbage", SATURDAY
        )
        == SATURDAY
    )
    # Stale past date beyond one garbage interval: today, not stale.
    assert (
        pickup_state.resolve_collection_date(
            [date(2026, 12, 4)], "garbage", SATURDAY
        )
        == SATURDAY
    )


def test_resolve_with_real_schedule_and_holiday_delay():
    # Friday collection, recycling anchored Dec 18; Christmas Friday
    # delays garbage to Saturday Dec 26.
    holidays = schedule.merge_holidays([], range(2026, 2028))
    pickups = schedule.upcoming_pickups(
        4, FRIDAY, holidays, date(2026, 12, 14)
    )
    garbage_dates = [
        p.actual for p in pickups if p.waste_type == "garbage"
    ]
    assert date(2026, 12, 26) in garbage_dates
    # Marking on the delayed Saturday belongs to that Saturday.
    assert (
        pickup_state.resolve_collection_date(
            garbage_dates, "garbage", date(2026, 12, 26)
        )
        == date(2026, 12, 26)
    )
    recycling_dates = [
        p.actual for p in pickups if p.waste_type == "recycling"
    ]
    assert recycling_dates[:2] == [FRIDAY, date(2027, 1, 2)]


def test_normalize_state_drops_malformed():
    raw = {
        "garbage": {
            "picked_up": True,
            "collection_date": "2026-12-18",
            "detected_at": "2026-12-18T14:34:00-06:00",
            "source": "camera",
        },
        "recycling": {"collection_date": "not-a-date"},
        "organics": {"collection_date": "2026-12-18"},
    }
    state = pickup_state.normalize_state(raw)
    assert list(state) == ["garbage"]
    assert pickup_state.normalize_state(None) == {}
    assert pickup_state.normalize_state("junk") == {}
    # Missing optional fields get defaults.
    state = pickup_state.normalize_state(
        {"garbage": {"collection_date": "2026-12-18"}}
    )
    assert state["garbage"]["picked_up"] is True
    assert state["garbage"]["source"] == "service"


def test_helper_counts_today():
    # On today counts; left on from yesterday, off, or missing does not.
    assert pickup_state.helper_counts_today("on", FRIDAY, FRIDAY)
    assert not pickup_state.helper_counts_today("on", FRIDAY, SATURDAY)
    assert not pickup_state.helper_counts_today("off", FRIDAY, FRIDAY)
    assert not pickup_state.helper_counts_today(None, None, FRIDAY)
    assert not pickup_state.helper_counts_today("unavailable", FRIDAY, FRIDAY)


def test_normalize_check_time():
    assert pickup_state.normalize_check_time("15:30:00", "12:30") == "15:30"
    assert pickup_state.normalize_check_time("9:05", "12:30") == "09:05"
    assert pickup_state.normalize_check_time(None, "12:30") == "12:30"
    assert pickup_state.normalize_check_time("", "15:30") == "15:30"
    assert pickup_state.normalize_check_time("25:99", "15:30") == "15:30"
    assert pickup_state.normalize_check_time("junk", "15:30") == "15:30"


def test_cart_out_night_before_belongs_to_tomorrow():
    dates = [FRIDAY, NEXT_FRIDAY]
    # Thu 21:00 check -> Friday's collection; sensor on Thu night and
    # Fri, off Sat (auto-reset after collection passes).
    assert (
        pickup_state.resolve_cart_out_collection_date(
            dates, "garbage", THURSDAY, 21
        )
        == FRIDAY
    )
    state = pickup_state.mark_cart_out(
        {}, "garbage", True, FRIDAY, "2026-12-17T21:00:00-06:00",
        source="camera",
    )
    assert pickup_state.is_cart_out(state, "garbage", THURSDAY)
    assert pickup_state.is_cart_out(state, "garbage", FRIDAY)
    assert not pickup_state.is_cart_out(state, "garbage", SATURDAY)
    assert pickup_state.verified_out(state, "garbage", FRIDAY) is True
    assert pickup_state.verified_out(state, "garbage", SATURDAY) is None
    assert state["cart_out"]["garbage"]["source"] == "camera"


def test_cart_out_morning_of_belongs_to_today():
    dates = [FRIDAY, NEXT_FRIDAY]
    assert (
        pickup_state.resolve_cart_out_collection_date(
            dates, "recycling", FRIDAY, 6
        )
        == FRIDAY
    )
    # Evening of collection day (tomorrow not a pickup) stays today.
    assert (
        pickup_state.resolve_cart_out_collection_date(
            dates, "garbage", FRIDAY, 21
        )
        == FRIDAY
    )
    # Morning before collection day: next pickup within interval.
    assert (
        pickup_state.resolve_cart_out_collection_date(
            dates, "garbage", THURSDAY, 6
        )
        == FRIDAY
    )


def test_cart_out_verified_not_out():
    state = pickup_state.mark_cart_out(
        {}, "recycling", False, FRIDAY, "2026-12-17T21:00:00-06:00"
    )
    assert not pickup_state.is_cart_out(state, "recycling", THURSDAY)
    assert pickup_state.verified_out(state, "recycling", THURSDAY) is False
    assert pickup_state.verified_out(state, "recycling", FRIDAY) is False
    # Put out later that night: positive mark wins.
    state = pickup_state.mark_cart_out(
        state, "recycling", True, FRIDAY, "2026-12-17T21:20:00-06:00"
    )
    assert pickup_state.is_cart_out(state, "recycling", FRIDAY)
    # Unchecked type: verified_out is None, not False.
    assert pickup_state.verified_out(state, "garbage", FRIDAY) is None


def test_cart_out_off_week_recycling_belongs_to_next():
    # Recycling only Dec 18 + Jan 2; a Thu Dec 24 evening check is
    # for garbage Dec 26 (holiday-delayed), recycling resolves to
    # its next collection Jan 2 (within 14-day interval).
    recycling_dates = [FRIDAY, date(2027, 1, 2)]
    assert (
        pickup_state.resolve_cart_out_collection_date(
            recycling_dates, "recycling", date(2026, 12, 24), 21
        )
        == date(2027, 1, 2)
    )
    # No usable dates: detected date.
    assert (
        pickup_state.resolve_cart_out_collection_date(
            [], "garbage", THURSDAY, 21
        )
        == THURSDAY
    )


def test_cart_out_state_survives_pickup_reset_and_normalize():
    state = pickup_state.mark_cart_out(
        {}, "garbage", True, FRIDAY, "2026-12-17T21:00:00-06:00"
    )
    state = pickup_state.mark_picked_up(
        state, "garbage", True, FRIDAY, "2026-12-18T14:34:00-06:00"
    )
    # Resetting pickups (one or all) keeps carts-out state.
    assert "cart_out" in pickup_state.reset_pickups(state, "garbage")
    reset = pickup_state.reset_pickups(state)
    assert pickup_state.is_cart_out(reset, "garbage", FRIDAY)
    # Round-trip through storage normalization; malformed dropped.
    raw = dict(state)
    raw["cart_out"] = {
        "garbage": dict(state["cart_out"]["garbage"]),
        "recycling": {"collection_date": "junk"},
    }
    normalized = pickup_state.normalize_state(raw)
    assert pickup_state.is_cart_out(normalized, "garbage", FRIDAY)
    assert "recycling" not in normalized["cart_out"]
    # v1.1.0 stored state (no cart_out key) still loads.
    old = pickup_state.normalize_state(
        {"garbage": {"collection_date": "2026-12-18"}}
    )
    assert "cart_out" not in old


def test_cart_out_does_not_mutate_input():
    original = pickup_state.mark_cart_out(
        {}, "garbage", True, FRIDAY, "2026-12-17T21:00:00-06:00"
    )
    pickup_state.mark_cart_out(
        original, "recycling", True, FRIDAY, "2026-12-17T21:00:00-06:00"
    )
    assert "recycling" not in original["cart_out"]
    try:
        pickup_state.mark_cart_out(
            {}, "organics", True, FRIDAY, "2026-12-17T21:00:00-06:00"
        )
    except ValueError:
        pass
    else:
        raise AssertionError("expected ValueError")


def test_helper_cart_out_counts():
    # On since night-before or morning-of counts; older does not.
    assert pickup_state.helper_cart_out_counts("on", THURSDAY, FRIDAY)
    assert pickup_state.helper_cart_out_counts("on", FRIDAY, FRIDAY)
    assert not pickup_state.helper_cart_out_counts(
        "on", date(2026, 12, 16), FRIDAY
    )
    assert not pickup_state.helper_cart_out_counts("off", FRIDAY, FRIDAY)
    assert not pickup_state.helper_cart_out_counts(None, None, FRIDAY)


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
