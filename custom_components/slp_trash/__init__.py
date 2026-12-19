"""St. Louis Park, MN trash collection integration.

Polls the city's Collection Schedule page for the official holiday
table and applies the city's one-day holiday delay rule to the
configured collection day.

Pickup detection: an external watcher (e.g. a driveway-camera vision
automation) marks garbage/recycling picked up via the
slp_trash.mark_picked_up service; the binary sensors hold that state
for the collection day and auto-reset the next day. Carts-out
detection works the same way via slp_trash.mark_cart_out: a
night-before check belongs to tomorrow's collection, a morning-of
check to today's.
"""
from __future__ import annotations

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import SlpTrashCoordinator
from .pickup_state import PICKUP_TYPES

PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR, Platform.CALENDAR]

SERVICE_MARK_PICKED_UP = "mark_picked_up"
SERVICE_RESET_PICKUPS = "reset_pickups"
SERVICE_MARK_CART_OUT = "mark_cart_out"

ATTR_WASTE_TYPE = "waste_type"
ATTR_PICKED_UP = "picked_up"
ATTR_OUT = "out"
ATTR_DETECTED_AT = "detected_at"
ATTR_SOURCE = "source"

MARK_PICKED_UP_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_WASTE_TYPE): vol.In(PICKUP_TYPES),
        vol.Optional(ATTR_PICKED_UP, default=True): cv.boolean,
        vol.Optional(ATTR_DETECTED_AT): cv.datetime,
        vol.Optional(ATTR_SOURCE, default="service"): cv.string,
    }
)

MARK_CART_OUT_SCHEMA = vol.Schema(
    {
        vol.Required(ATTR_WASTE_TYPE): vol.In(PICKUP_TYPES),
        vol.Optional(ATTR_OUT, default=True): cv.boolean,
        vol.Optional(ATTR_DETECTED_AT): cv.datetime,
        vol.Optional(ATTR_SOURCE, default="service"): cv.string,
    }
)

RESET_PICKUPS_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_WASTE_TYPE): vol.In(PICKUP_TYPES),
    }
)


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = SlpTrashCoordinator(hass, entry)
    await coordinator.async_load_pickup_state()
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    _register_services(hass)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unloaded = await hass.config_entries.async_unload_platforms(
        entry, PLATFORMS
    )
    if unloaded:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unloaded


async def _async_reload_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


def _coordinators(hass: HomeAssistant) -> list[SlpTrashCoordinator]:
    coordinators = list(hass.data.get(DOMAIN, {}).values())
    if not coordinators:
        raise ServiceValidationError(
            "St. Louis Park Trash is not set up",
            translation_domain=DOMAIN,
            translation_key="not_set_up",
        )
    return coordinators


def _register_services(hass: HomeAssistant) -> None:
    # Register per service so an upgrade that adds a service picks it
    # up on entry reload, not only on HA restart.

    async def _mark_picked_up(call: ServiceCall) -> None:
        detected_at = call.data.get(ATTR_DETECTED_AT)
        if detected_at is not None and detected_at.tzinfo is None:
            detected_at = detected_at.replace(
                tzinfo=dt_util.DEFAULT_TIME_ZONE
            )
        for coordinator in _coordinators(hass):
            await coordinator.async_mark_picked_up(
                call.data[ATTR_WASTE_TYPE],
                picked_up=call.data[ATTR_PICKED_UP],
                detected_at=detected_at,
                source=call.data[ATTR_SOURCE],
            )

    async def _reset_pickups(call: ServiceCall) -> None:
        for coordinator in _coordinators(hass):
            await coordinator.async_reset_pickups(
                call.data.get(ATTR_WASTE_TYPE)
            )

    async def _mark_cart_out(call: ServiceCall) -> None:
        detected_at = call.data.get(ATTR_DETECTED_AT)
        if detected_at is not None and detected_at.tzinfo is None:
            detected_at = detected_at.replace(
                tzinfo=dt_util.DEFAULT_TIME_ZONE
            )
        for coordinator in _coordinators(hass):
            await coordinator.async_mark_cart_out(
                call.data[ATTR_WASTE_TYPE],
                out=call.data[ATTR_OUT],
                detected_at=detected_at,
                source=call.data[ATTR_SOURCE],
            )

    if not hass.services.has_service(DOMAIN, SERVICE_MARK_PICKED_UP):
        hass.services.async_register(
            DOMAIN,
            SERVICE_MARK_PICKED_UP,
            _mark_picked_up,
            schema=MARK_PICKED_UP_SCHEMA,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_RESET_PICKUPS):
        hass.services.async_register(
            DOMAIN,
            SERVICE_RESET_PICKUPS,
            _reset_pickups,
            schema=RESET_PICKUPS_SCHEMA,
        )
    if not hass.services.has_service(DOMAIN, SERVICE_MARK_CART_OUT):
        hass.services.async_register(
            DOMAIN,
            SERVICE_MARK_CART_OUT,
            _mark_cart_out,
            schema=MARK_CART_OUT_SCHEMA,
        )
