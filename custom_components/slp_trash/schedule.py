"""Pure schedule logic for St. Louis Park, MN trash collection.

No Home Assistant imports here so the logic is unit-testable standalone.

City rules (https://www.stlouisparkmn.gov/Services/Garbage-and-Recycling/Collection-Schedule):
- Garbage: weekly on collection day
- Recycling: every other week on collection day
- Organics: weekly on collection day
- Yard waste: weekly April through November
- Six holidays delay collection: New Year's Day, Memorial Day,
  Independence Day, Labor Day, Thanksgiving, Christmas Day.
  If the holiday falls on a weekday, collection on/after it that week
  is delayed one day. Weekend holidays cause no delay.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta

CITY_URL = (
    "https://www.stlouisparkmn.gov/Services/Garbage-and-Recycling/"
    "Collection-Schedule"
)

WASTE_TYPES = ("garbage", "recycling", "organics", "yard_waste")


@dataclass(frozen=True)
class Holiday:
    name: str
    day: date
    delays: bool  # False when the city says "No delay in collection."


@dataclass(frozen=True)
class Pickup:
    waste_type: str
    nominal: date  # regular collection day before holiday shift
    actual: date  # day the cart is really collected
    delayed_by: str | None = None  # holiday name when shifted


# ---------------------------------------------------------------- parsing

_MONTHS = {
    m: i
    for i, m in enumerate(
        [
            "january", "february", "march", "april", "may", "june",
            "july", "august", "september", "october", "november", "december",
        ],
        start=1,
    )
}
_MONTHS.update({m[:3]: i for m, i in list(_MONTHS.items())})
_MONTHS["sept"] = 9

_DATE_RE = re.compile(
    r"(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
    r"([A-Za-z]+)\.?\s+(\d{1,2}),\s+(\d{4})"
)
_TAG_RE = re.compile(r"<[^>]+>")
_ROW_RE = re.compile(r"<tr[^>]*>(.*?)</tr>", re.S | re.I)
_CELL_RE = re.compile(r"<t[dh][^>]*>(.*?)</t[dh]>", re.S | re.I)


def _clean(fragment: str) -> str:
    text = _TAG_RE.sub(" ", fragment)
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&#39;", "'")
        .replace("&rsquo;", "'")
    )
    return re.sub(r"\s+", " ", text).strip()


def parse_city_holidays(html: str) -> list[Holiday]:
    """Parse the holiday table from the city's Collection Schedule page."""
    holidays: list[Holiday] = []
    for row in _ROW_RE.findall(html):
        cells = [_clean(c) for c in _CELL_RE.findall(row)]
        if len(cells) < 3:
            continue
        name, date_text, schedule = cells[0], cells[1], cells[2]
        match = _DATE_RE.search(date_text)
        if not match or name.lower() == "holiday":
            continue
        month = _MONTHS.get(match.group(1).lower())
        if not month:
            continue
        try:
            day = date(int(match.group(3)), month, int(match.group(2)))
        except ValueError:
            continue
        delays = "no delay" not in schedule.lower()
        holidays.append(Holiday(name=name, day=day, delays=delays))
    return holidays


# ------------------------------------------------------- computed fallback

def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    return first + timedelta(days=offset + 7 * (n - 1))


def _last_weekday(year: int, month: int, weekday: int) -> date:
    if month == 12:
        last = date(year, 12, 31)
    else:
        last = date(year, month + 1, 1) - timedelta(days=1)
    return last - timedelta(days=(last.weekday() - weekday) % 7)


def computed_holidays(year: int) -> list[Holiday]:
    """The city's six delay holidays, computed (used if the fetch fails)."""
    raw = [
        ("New Year's Day", date(year, 1, 1)),
        ("Memorial Day", _last_weekday(year, 5, 0)),
        ("Independence Day", date(year, 7, 4)),
        ("Labor Day", _nth_weekday(year, 9, 0, 1)),
        ("Thanksgiving", _nth_weekday(year, 11, 3, 4)),
        ("Christmas Day", date(year, 12, 25)),
    ]
    return [
        Holiday(name=name, day=day, delays=day.weekday() < 5)
        for name, day in raw
    ]


def merge_holidays(
    city: list[Holiday], years: range
) -> list[Holiday]:
    """City table wins; computed holidays fill years the table lacks."""
    covered = {h.day.year for h in city}
    merged = list(city)
    for year in years:
        # A year counts as covered only if the table lists most of it;
        # the published table spans parts of two years.
        count = sum(1 for h in city if h.day.year == year)
        if year not in covered or count < 4:
            known = {(h.name, h.day) for h in merged}
            for holiday in computed_holidays(year):
                if (holiday.name, holiday.day) not in known and not any(
                    h.name == holiday.name and h.day.year == year
                    for h in merged
                ):
                    merged.append(holiday)
    return sorted(merged, key=lambda h: h.day)


# ---------------------------------------------------------------- schedule

def _shift(nominal: date, holidays: list[Holiday]) -> tuple[date, str | None]:
    """Apply the city's one-day delay for a nominal collection date."""
    monday = nominal - timedelta(days=nominal.weekday())
    sunday = monday + timedelta(days=6)
    for holiday in holidays:
        if (
            holiday.delays
            and holiday.day.weekday() < 5
            and monday <= holiday.day <= nominal
            and holiday.day <= sunday
        ):
            return nominal + timedelta(days=1), holiday.name
    return nominal, None


def upcoming_pickups(
    collection_weekday: int,
    recycling_anchor: date,
    holidays: list[Holiday],
    today: date,
    *,
    organics: bool = True,
    yard_waste: bool = True,
    horizon_days: int = 120,
) -> list[Pickup]:
    """All pickups (actual date >= today) within the horizon, sorted."""
    pickups: list[Pickup] = []
    # Start a week early so a delayed pickup still shows on its real day.
    start = today - timedelta(days=7)
    end = today + timedelta(days=horizon_days)

    nominal = start + timedelta(
        days=(collection_weekday - start.weekday()) % 7
    )
    while nominal <= end:
        actual, delayed_by = _shift(nominal, holidays)
        if actual >= today:
            pickups.append(Pickup("garbage", nominal, actual, delayed_by))
            if organics:
                pickups.append(
                    Pickup("organics", nominal, actual, delayed_by)
                )
            if yard_waste and 4 <= nominal.month <= 11:
                pickups.append(
                    Pickup("yard_waste", nominal, actual, delayed_by)
                )
            weeks = (nominal - recycling_anchor).days // 7
            if (nominal - recycling_anchor).days % 7 == 0 and weeks % 2 == 0:
                pickups.append(
                    Pickup("recycling", nominal, actual, delayed_by)
                )
        nominal += timedelta(days=7)

    return sorted(pickups, key=lambda p: (p.actual, p.waste_type))


def next_pickup(pickups: list[Pickup], waste_type: str) -> Pickup | None:
    for pickup in pickups:
        if pickup.waste_type == waste_type:
            return pickup
    return None
