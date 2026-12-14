"""Tests for the SLP trash schedule logic (standalone, no HA needed)."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).parent.parent / "custom_components" / "slp_trash")
)
import schedule  # noqa: E402

FRIDAY = 4
ANCHOR = date(2026, 12, 18)  # recycling Friday
TODAY = date(2026, 12, 14)  # Monday

CITY_HTML = """
<table>
<tr><th>Holiday</th><th>Date</th><th>Schedule</th></tr>
<tr><td>Labor Day</td><td>Monday, Sept. 7, 2026</td>
<td>No collection Monday. Collection delayed one day rest of the week.</td></tr>
<tr><td>Thanksgiving</td><td>Thursday, Nov. 26, 2026</td>
<td>No collection Thursday. Collection delayed one day rest of the week.</td></tr>
<tr><td>Christmas Day</td><td>Friday, Dec. 25, 2026</td>
<td>No collection Friday. Friday collection delayed one day.</td></tr>
<tr><td>New Year's Day</td><td>Friday, Jan. 1, 2027</td>
<td>No collection Friday. Friday collection delayed one day.</td></tr>
<tr><td>Memorial Day</td><td>Monday, May 31, 2027</td>
<td>No collection Monday. Collection delayed one day rest of the week.</td></tr>
<tr><td>Independence Day</td><td>Sunday, July 4, 2027</td>
<td>No delay in collection.</td></tr>
</table>
"""


def holidays():
    city = schedule.parse_city_holidays(CITY_HTML)
    return schedule.merge_holidays(city, range(2026, 2029))


def test_parse_city_table():
    parsed = schedule.parse_city_holidays(CITY_HTML)
    assert len(parsed) == 6
    xmas = [h for h in parsed if h.name == "Christmas Day"][0]
    assert xmas.day == date(2026, 12, 25) and xmas.delays
    july = [h for h in parsed if h.name == "Independence Day"][0]
    assert july.day == date(2027, 7, 4) and not july.delays


def test_next_pickups_from_dec14():
    pickups = schedule.upcoming_pickups(FRIDAY, ANCHOR, holidays(), TODAY)
    garbage = schedule.next_pickup(pickups, "garbage")
    recycling = schedule.next_pickup(pickups, "recycling")
    assert garbage.actual == date(2026, 12, 18)
    assert recycling.actual == date(2026, 12, 18)


def test_christmas_and_new_year_delay_to_saturday():
    pickups = schedule.upcoming_pickups(FRIDAY, ANCHOR, holidays(), TODAY)
    garbage = [p for p in pickups if p.waste_type == "garbage"]
    assert garbage[1].nominal == date(2026, 12, 25)
    assert garbage[1].actual == date(2026, 12, 26)
    assert garbage[1].delayed_by == "Christmas Day"
    assert garbage[2].nominal == date(2027, 1, 1)
    assert garbage[2].actual == date(2027, 1, 2)
    # Recycling skips Christmas week (anchor Dec 18, next Jan 1 -> Jan 2)
    recycling = [p for p in pickups if p.waste_type == "recycling"]
    assert recycling[1].nominal == date(2027, 1, 1)
    assert recycling[1].actual == date(2027, 1, 2)


def test_thanksgiving_delays_friday():
    pickups = schedule.upcoming_pickups(
        FRIDAY, ANCHOR, holidays(), date(2026, 11, 23)
    )
    garbage = schedule.next_pickup(pickups, "garbage")
    assert garbage.nominal == date(2026, 11, 27)
    assert garbage.actual == date(2026, 11, 28)
    assert garbage.delayed_by == "Thanksgiving"


def test_yard_waste_season():
    winter = schedule.upcoming_pickups(FRIDAY, ANCHOR, holidays(), TODAY)
    assert schedule.next_pickup(winter, "yard_waste").actual.month == 4
    summer = schedule.upcoming_pickups(
        FRIDAY, ANCHOR, holidays(), date(2027, 6, 1)
    )
    assert schedule.next_pickup(summer, "yard_waste") is not None


def test_computed_fallback():
    computed = schedule.computed_holidays(2027)
    by_name = {h.name: h for h in computed}
    assert by_name["Memorial Day"].day == date(2027, 5, 31)
    assert by_name["Labor Day"].day == date(2027, 9, 6)
    assert by_name["Thanksgiving"].day == date(2027, 11, 25)
    assert not by_name["Independence Day"].delays  # Sunday


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"PASS {name}")
