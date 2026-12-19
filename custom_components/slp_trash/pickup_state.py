"""Pure pickup-detection state logic.

No Home Assistant imports here so the logic is unit-testable standalone,
like schedule.py. The coordinator persists this state with HA's Store
and the binary sensors read it.

State shape (JSON-serializable, one record per waste type)::

    {
        "garbage": {
            "picked_up": True,
            "collection_date": "2026-12-18",
            "detected_at": "2026-12-18T14:34:00-06:00",
            "source": "service",
        },
        "recycling": {...},
    }

A record only counts on its collection_date: the binary sensor reads
on that day and off again the next day (auto-reset), while the record
is kept so last_detected_at survives.
"""
from __future__ import annotations

from datetime import date

PICKUP_TYPES = ("garbage", "recycling")

# Days between collections, used to decide whether a past pickup date
# is still the "current" collection when marking after the fact.
INTERVAL_DAYS = {"garbage": 7, "recycling": 14}


def empty_state() -> dict:
    return {}


def normalize_state(raw) -> dict:
    """Validate state loaded from storage; drop anything malformed."""
    state: dict = {}
    if not isinstance(raw, dict):
        return state
    for waste_type in PICKUP_TYPES:
        record = raw.get(waste_type)
        if not isinstance(record, dict):
            continue
        try:
            collection_date = date.fromisoformat(
                str(record["collection_date"])
            )
        except (KeyError, ValueError):
            continue
        state[waste_type] = {
            "picked_up": bool(record.get("picked_up", True)),
            "collection_date": collection_date.isoformat(),
            "detected_at": record.get("detected_at"),
            "source": record.get("source") or "service",
        }
    return state


def resolve_collection_date(
    pickup_dates,
    waste_type: str,
    today: date,
) -> date:
    """Which collection a mark made today belongs to.

    Today if today is a pickup day for the type; otherwise the most
    recent past pickup, as long as it is within one collection
    interval (so a late/next-morning detection still lands on the
    collection it saw, and a mark on a non-collection day cannot
    pre-mark the upcoming pickup). Falls back to today when no usable
    date is known.
    """
    dates = sorted(set(pickup_dates))
    if today in dates:
        return today
    past = [day for day in dates if day < today]
    if past:
        latest = past[-1]
        if (today - latest).days < INTERVAL_DAYS.get(waste_type, 7):
            return latest
    return today


def mark_picked_up(
    state: dict,
    waste_type: str,
    picked_up: bool,
    collection_date: date,
    detected_at: str,
    source: str = "service",
) -> dict:
    """Return a new state with one type marked (input not mutated)."""
    if waste_type not in PICKUP_TYPES:
        raise ValueError(f"Unknown waste type: {waste_type}")
    new_state = {key: dict(value) for key, value in state.items()}
    new_state[waste_type] = {
        "picked_up": bool(picked_up),
        "collection_date": collection_date.isoformat(),
        "detected_at": detected_at,
        "source": source or "service",
    }
    return new_state


def reset_pickups(state: dict, waste_type: str | None = None) -> dict:
    """Return a new state with one type (or all) cleared."""
    if waste_type is None:
        return empty_state()
    if waste_type not in PICKUP_TYPES:
        raise ValueError(f"Unknown waste type: {waste_type}")
    return {
        key: dict(value)
        for key, value in state.items()
        if key != waste_type
    }


def is_picked_up(state: dict, waste_type: str, today: date) -> bool:
    """True only on the collection_date the mark belongs to."""
    record = state.get(waste_type)
    if not record or not record.get("picked_up"):
        return False
    return record.get("collection_date") == today.isoformat()


def helper_counts_today(
    helper_state: str | None,
    helper_last_changed: date | None,
    today: date,
) -> bool:
    """Whether a mirrored input_boolean means "picked up today".

    The helper must be on and have turned on today, so a helper left
    on from a previous collection (missed midnight reset, HA down)
    does not count as today's pickup.
    """
    return helper_state == "on" and helper_last_changed == today


def normalize_check_time(value, default: str) -> str:
    """Normalize a check time to HH:MM (TimeSelector gives HH:MM:SS)."""
    if not value:
        return default
    parts = str(value).split(":")
    try:
        hour = int(parts[0])
        minute = int(parts[1]) if len(parts) > 1 else 0
    except (ValueError, IndexError):
        return default
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return default
    return f"{hour:02d}:{minute:02d}"
