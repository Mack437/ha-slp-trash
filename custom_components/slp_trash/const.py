"""Constants for the St. Louis Park Trash integration."""

DOMAIN = "slp_trash"

CONF_COLLECTION_WEEKDAY = "collection_weekday"
CONF_RECYCLING_ANCHOR = "recycling_anchor"
CONF_ORGANICS = "organics"
CONF_YARD_WASTE = "yard_waste"

# Pickup-detection options (entry options; all optional so entries
# created before 1.1.0 keep working with the defaults).
CONF_CAMERA_ENTITY = "camera_entity"
CONF_GARBAGE_CHECK_TIME = "garbage_check_time"
CONF_RECYCLING_CHECK_TIME = "recycling_check_time"
# Optional input_boolean helpers mirrored with the picked-up state, so
# external watchers that can only toggle helpers (e.g. an allowlisted
# service bridge without the slp_trash domain) can still mark pickup.
CONF_GARBAGE_HELPER = "garbage_helper"
CONF_RECYCLING_HELPER = "recycling_helper"

# When an external watcher (camera/vision automation) should have
# confirmed pickup by. Based on observed Dec 2026 collection times:
# recycling truck ~12:02, garbage truck ~14:34.
DEFAULT_GARBAGE_CHECK_TIME = "18:00"
DEFAULT_RECYCLING_CHECK_TIME = "18:00"

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday"]

TYPE_NAMES = {
    "garbage": "Garbage",
    "recycling": "Recycling",
    "organics": "Organics",
    "yard_waste": "Yard Waste",
}
TYPE_ICONS = {
    "garbage": "mdi:trash-can-outline",
    "recycling": "mdi:recycle",
    "organics": "mdi:leaf",
    "yard_waste": "mdi:grass",
}
