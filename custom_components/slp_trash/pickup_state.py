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

Carts-out state lives under a "cart_out" key in the same stored dict,
one record per waste type with "out" instead of "picked_up". A
night-before check belongs to tomorrow's collection and a morning-of
check to today's; the cart-out sensor reads on from verification
until that collection date passes, then auto-resets.
"""
from __future__ import annotations

from datetime import date, timedelta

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
    cart_out = _normalize_cart_out(raw.get("cart_out"))
    if cart_out:
        state["cart_out"] = cart_out
    return state


def _normalize_cart_out(raw) -> dict:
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
            "out": bool(record.get("out", True)),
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
        # Clearing pickup marks must not wipe carts-out state.
        cart_out = state.get("cart_out")
        return {"cart_out": dict(cart_out)} if cart_out else empty_state()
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


# ------------------------------------------------------------ carts out

# A check at/after this hour is an evening (night-before) check.
EVENING_HOUR = 12


def resolve_cart_out_collection_date(
    pickup_dates,
    waste_type: str,
    detected_date: date,
    detected_hour: int = 0,
) -> date:
    """Which collection a carts-out check belongs to.

    An evening check the day before a pickup belongs to tomorrow's
    collection; a morning-of (or any same-day) check belongs to
    today's. Otherwise the next pickup on/after the detected date,
    as long as it is within one collection interval, so verifying a
    cart out early still lands on the collection it is out for.
    Falls back to the detected date when no usable date is known.
    """
    dates = sorted(set(pickup_dates))
    tomorrow = detected_date + timedelta(days=1)
    if detected_hour >= EVENING_HOUR and tomorrow in dates:
        return tomorrow
    if detected_date in dates:
        return detected_date
    upcoming = [day for day in dates if day > detected_date]
    if upcoming:
        nxt = upcoming[0]
        if (nxt - detected_date).days <= INTERVAL_DAYS.get(
            waste_type, 7
        ):
            return nxt
    return detected_date


def mark_cart_out(
    state: dict,
    waste_type: str,
    out: bool,
    collection_date: date,
    detected_at: str,
    source: str = "service",
) -> dict:
    """Return a new state with one cart marked out/not (no mutation)."""
    if waste_type not in PICKUP_TYPES:
        raise ValueError(f"Unknown waste type: {waste_type}")
    new_state = {
        key: (dict(value) if isinstance(value, dict) else value)
        for key, value in state.items()
    }
    cart_out = {
        key: dict(value)
        for key, value in new_state.get("cart_out", {}).items()
    }
    cart_out[waste_type] = {
        "out": bool(out),
        "collection_date": collection_date.isoformat(),
        "detected_at": detected_at,
        "source": source or "service",
    }
    new_state["cart_out"] = cart_out
    return new_state


def cart_out_record(
    state: dict, waste_type: str, today: date
) -> dict | None:
    """Record for the upcoming/current collection, else None.

    A record whose collection date has passed no longer counts
    (auto-reset); it is kept in state for last_detected_at.
    """
    record = state.get("cart_out", {}).get(waste_type)
    if not record:
        return None
    if record.get("collection_date", "") < today.isoformat():
        return None
    return record


def is_cart_out(state: dict, waste_type: str, today: date) -> bool:
    """True when verified out for the upcoming/current collection."""
    record = cart_out_record(state, waste_type, today)
    return bool(record and record.get("out"))


def verified_out(
    state: dict, waste_type: str, today: date
) -> bool | None:
    """True/False if checked for upcoming/current collection, else
    None (not checked yet, or the checked collection has passed)."""
    record = cart_out_record(state, waste_type, today)
    if record is None:
        return None
    return bool(record.get("out"))


def helper_cart_out_counts(
    helper_state: str | None,
    helper_last_changed: date | None,
    today: date,
) -> bool:
    """Whether a mirrored helper means "cart verified out".

    The helper must be on and have turned on today (morning-of) or
    yesterday (night-before), so a helper left on from a previous
    collection does not count. The integration also turns helpers
    off at midnight; the stored record carries the state past that.
    """
    return helper_state == "on" and helper_last_changed in (
        today,
        today - timedelta(days=1),
    )
