"""Calendar of upcoming pickups."""
from __future__ import annotations

from datetime import datetime, time, timedelta

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN, TYPE_NAMES
from .coordinator import SlpTrashCoordinator
from .schedule import CITY_URL


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SlpTrashCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SlpTrashCalendar(coordinator, entry)])


class SlpTrashCalendar(
    CoordinatorEntity[SlpTrashCoordinator], CalendarEntity
):
    _attr_has_entity_name = True
    _attr_name = "Trash Collection"
    _attr_icon = "mdi:trash-can-outline"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_calendar"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="St. Louis Park Trash",
            manufacturer="City of St. Louis Park",
            configuration_url=CITY_URL,
        )

    def _events(self) -> list[CalendarEvent]:
        tz = dt_util.DEFAULT_TIME_ZONE
        events = []
        for pickup in self.coordinator.data.pickups:
            start = datetime.combine(pickup.actual, time(7, 0), tzinfo=tz)
            summary = f"{TYPE_NAMES[pickup.waste_type]} pickup"
            if pickup.delayed_by:
                summary += f" (delayed: {pickup.delayed_by})"
            events.append(
                CalendarEvent(
                    summary=summary,
                    start=start,
                    end=start + timedelta(hours=1),
                    description=(
                        "Set carts out by 7 a.m. "
                        f"Regular day: {pickup.nominal.isoformat()}"
                    ),
                )
            )
        return events

    @property
    def event(self) -> CalendarEvent | None:
        now = dt_util.now()
        for event in self._events():
            if event.end > now:
                return event
        return None

    async def async_get_events(self, hass, start_date, end_date):
        return [
            event
            for event in self._events()
            if start_date <= event.start < end_date
        ]
