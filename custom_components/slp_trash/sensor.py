"""Next-pickup sensors."""
from __future__ import annotations

from datetime import date

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN, TYPE_ICONS, TYPE_NAMES
from .coordinator import SlpTrashCoordinator
from .schedule import CITY_URL, next_pickup


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SlpTrashCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SlpTrashSensor(coordinator, entry, waste_type)
        for waste_type in TYPE_NAMES
    )


class SlpTrashSensor(CoordinatorEntity[SlpTrashCoordinator], SensorEntity):
    _attr_device_class = SensorDeviceClass.DATE
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, waste_type):
        super().__init__(coordinator)
        self._waste_type = waste_type
        self._attr_name = f"Next {TYPE_NAMES[waste_type]}"
        self._attr_icon = TYPE_ICONS[waste_type]
        self._attr_unique_id = f"{entry.entry_id}_{waste_type}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="St. Louis Park Trash",
            manufacturer="City of St. Louis Park",
            configuration_url=CITY_URL,
        )

    @property
    def native_value(self) -> date | None:
        pickup = next_pickup(
            self.coordinator.data.pickups, self._waste_type
        )
        return pickup.actual if pickup else None

    @property
    def extra_state_attributes(self):
        pickup = next_pickup(
            self.coordinator.data.pickups, self._waste_type
        )
        if pickup is None:
            return {"schedule_source": self.coordinator.data.source}
        today = dt_util.now().date()
        return {
            "days_until": (pickup.actual - today).days,
            "regular_day": pickup.nominal.isoformat(),
            "holiday_delay": pickup.delayed_by,
            "schedule_source": self.coordinator.data.source,
        }
