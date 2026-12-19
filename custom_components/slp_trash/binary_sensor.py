"""Picked-up and cart-out binary sensors.

State is marked externally (camera/vision automation calling the
slp_trash.mark_picked_up / mark_cart_out services, or toggling the
mirrored helpers) and persisted by the coordinator. A picked-up
sensor reads on only on the collection_date its mark belongs to,
then auto-resets the next day. A cart-out sensor reads on from
verification (night before or morning of) until that collection
date passes.
"""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import pickup_state
from .const import DOMAIN, TYPE_ICONS, TYPE_NAMES
from .coordinator import SlpTrashCoordinator
from .schedule import CITY_URL


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: SlpTrashCoordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            SlpTrashPickedUpSensor(coordinator, entry, waste_type)
            for waste_type in pickup_state.PICKUP_TYPES
        ]
        + [
            SlpTrashCartOutSensor(coordinator, entry, waste_type)
            for waste_type in pickup_state.PICKUP_TYPES
        ]
    )


class SlpTrashPickedUpSensor(
    CoordinatorEntity[SlpTrashCoordinator], BinarySensorEntity
):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, waste_type):
        super().__init__(coordinator)
        self._waste_type = waste_type
        self._attr_name = f"{TYPE_NAMES[waste_type]} Picked Up"
        self._attr_icon = TYPE_ICONS[waste_type]
        self._attr_unique_id = f"{entry.entry_id}_{waste_type}_picked_up"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="St. Louis Park Trash",
            manufacturer="City of St. Louis Park",
            configuration_url=CITY_URL,
        )

    def _helper_on_today(self, today) -> bool:
        """Mirrored helper counts only on a collection day for the
        type, so a stray toggle on an off day/week shows nothing."""
        return (
            self.coordinator.collection_date_for(self._waste_type, today)
            == today
            and self.coordinator.helper_picked_up_today(
                self._waste_type, today
            )
        )

    @property
    def is_on(self) -> bool:
        today = dt_util.now().date()
        return pickup_state.is_picked_up(
            self.coordinator.pickup_state, self._waste_type, today
        ) or self._helper_on_today(today)

    @property
    def extra_state_attributes(self):
        today = dt_util.now().date()
        record = self.coordinator.pickup_state.get(self._waste_type)
        current = (
            record
            if record
            and record.get("collection_date") == today.isoformat()
            else None
        )
        helper_on = self._helper_on_today(today)
        if current is None and helper_on:
            # Helper toggled before/without a stored record.
            helper = self.coordinator.helper_entity(self._waste_type)
            helper_state = (
                self.hass.states.get(helper) if helper else None
            )
            current = {
                "picked_up": True,
                "collection_date": today.isoformat(),
                "detected_at": (
                    dt_util.as_local(
                        helper_state.last_changed
                    ).isoformat()
                    if helper_state
                    else None
                ),
                "source": "helper",
            }
        return {
            "collection_date": (
                current["collection_date"]
                if current
                else self.coordinator.collection_date_for(
                    self._waste_type, today
                ).isoformat()
            ),
            "detected_at": current["detected_at"] if current else None,
            "last_detected_at": (
                record["detected_at"] if record else None
            ),
            "last_collection_date": (
                record["collection_date"] if record else None
            ),
            "marked_picked_up": (
                current["picked_up"] if current else None
            ),
            "source": current["source"] if current else None,
            "camera_entity": self.coordinator.camera_entity,
            "helper_entity": self.coordinator.helper_entity(
                self._waste_type
            ),
            "check_time": self.coordinator.check_time(self._waste_type),
            "garbage_check_time": self.coordinator.garbage_check_time,
            "recycling_check_time": (
                self.coordinator.recycling_check_time
            ),
        }


class SlpTrashCartOutSensor(
    CoordinatorEntity[SlpTrashCoordinator], BinarySensorEntity
):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, waste_type):
        super().__init__(coordinator)
        self._waste_type = waste_type
        self._attr_name = f"{TYPE_NAMES[waste_type]} Cart Out"
        self._attr_icon = TYPE_ICONS[waste_type]
        self._attr_unique_id = f"{entry.entry_id}_{waste_type}_cart_out"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="St. Louis Park Trash",
            manufacturer="City of St. Louis Park",
            configuration_url=CITY_URL,
        )

    @property
    def is_on(self) -> bool:
        today = dt_util.now().date()
        return pickup_state.is_cart_out(
            self.coordinator.pickup_state, self._waste_type, today
        ) or self.coordinator.helper_cart_out_verified(
            self._waste_type, today
        )

    @property
    def extra_state_attributes(self):
        today = dt_util.now().date()
        record = (
            self.coordinator.pickup_state.get("cart_out", {}).get(
                self._waste_type
            )
        )
        current = pickup_state.cart_out_record(
            self.coordinator.pickup_state, self._waste_type, today
        )
        helper_on = self.coordinator.helper_cart_out_verified(
            self._waste_type, today
        )
        if current is None and helper_on:
            # Helper toggled before/without a stored record.
            helper = self.coordinator.cart_out_helper_entity(
                self._waste_type
            )
            helper_state = (
                self.hass.states.get(helper) if helper else None
            )
            detected = (
                dt_util.as_local(helper_state.last_changed)
                if helper_state
                else dt_util.now()
            )
            current = {
                "out": True,
                "collection_date": (
                    self.coordinator.cart_out_collection_date_for(
                        self._waste_type, detected
                    ).isoformat()
                ),
                "detected_at": detected.isoformat(),
                "source": "helper",
            }
        return {
            "collection_date": (
                current["collection_date"]
                if current
                else self.coordinator.cart_out_collection_date_for(
                    self._waste_type, dt_util.now()
                ).isoformat()
            ),
            "detected_at": current["detected_at"] if current else None,
            "last_detected_at": (
                record["detected_at"] if record else None
            ),
            "last_collection_date": (
                record["collection_date"] if record else None
            ),
            # True = verified at curb, False = verified NOT out,
            # None = not checked for this collection yet.
            "verified_out": (
                current["out"] if current else None
            ),
            "source": current["source"] if current else None,
            "camera_entity": self.coordinator.camera_entity,
            "helper_entity": self.coordinator.cart_out_helper_entity(
                self._waste_type
            ),
            "carts_out_night_check_time": (
                self.coordinator.carts_out_night_check_time
            ),
            "carts_out_morning_check_time": (
                self.coordinator.carts_out_morning_check_time
            ),
            "night_check_time": (
                self.coordinator.carts_out_night_check_time
            ),
            "morning_check_time": (
                self.coordinator.carts_out_morning_check_time
            ),
        }
