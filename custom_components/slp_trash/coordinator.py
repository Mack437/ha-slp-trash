"""Data coordinator: fetch the city holiday table, compute pickups."""
from __future__ import annotations

import logging
from datetime import date, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_COLLECTION_WEEKDAY,
    CONF_ORGANICS,
    CONF_RECYCLING_ANCHOR,
    CONF_YARD_WASTE,
    DOMAIN,
)
from .schedule import (
    CITY_URL,
    Holiday,
    Pickup,
    merge_holidays,
    parse_city_holidays,
    upcoming_pickups,
)

_LOGGER = logging.getLogger(__name__)


class SlpTrashData:
    def __init__(self, pickups, holidays, source):
        self.pickups: list[Pickup] = pickups
        self.holidays: list[Holiday] = holidays
        self.source: str = source  # "city" or "computed-fallback"


class SlpTrashCoordinator(DataUpdateCoordinator[SlpTrashData]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(hours=12),
        )
        self.entry = entry

    async def _async_update_data(self) -> SlpTrashData:
        today = dt_util.now().date()
        city_holidays: list[Holiday] = []
        source = "computed-fallback"
        try:
            session = async_get_clientsession(self.hass)
            async with session.get(
                CITY_URL, timeout=30
            ) as response:
                response.raise_for_status()
                html = await response.text()
            city_holidays = parse_city_holidays(html)
            if city_holidays:
                source = "city"
            else:
                _LOGGER.warning(
                    "No holiday table parsed from %s; using computed "
                    "holidays",
                    CITY_URL,
                )
        except Exception as err:  # noqa: BLE001 - fall back, keep working
            _LOGGER.warning(
                "Could not fetch city schedule (%s); using computed "
                "holidays",
                err,
            )

        holidays = merge_holidays(
            city_holidays, range(today.year - 1, today.year + 3)
        )
        data = self.entry.data
        anchor = date.fromisoformat(data[CONF_RECYCLING_ANCHOR])
        pickups = upcoming_pickups(
            int(data[CONF_COLLECTION_WEEKDAY]),
            anchor,
            holidays,
            today,
            organics=bool(data.get(CONF_ORGANICS, True)),
            yard_waste=bool(data.get(CONF_YARD_WASTE, True)),
        )
        return SlpTrashData(pickups, holidays, source)
