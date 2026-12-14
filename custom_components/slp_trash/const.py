"""Constants for the St. Louis Park Trash integration."""

DOMAIN = "slp_trash"

CONF_COLLECTION_WEEKDAY = "collection_weekday"
CONF_RECYCLING_ANCHOR = "recycling_anchor"
CONF_ORGANICS = "organics"
CONF_YARD_WASTE = "yard_waste"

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
