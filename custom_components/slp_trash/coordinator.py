"""Data coordinator: fetch the city holiday table, compute pickups."""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import pickup_state
from .const import (
    CONF_CAMERA_ENTITY,
    CONF_CARTS_OUT_MORNING_CHECK_TIME,
    CONF_CARTS_OUT_NIGHT_CHECK_TIME,
    CONF_COLLECTION_WEEKDAY,
    CONF_GARBAGE_CART_OUT_HELPER,
    CONF_GARBAGE_CHECK_TIME,
    CONF_GARBAGE_HELPER,
    CONF_ORGANICS,
    CONF_RECYCLING_ANCHOR,
    CONF_RECYCLING_CART_OUT_HELPER,
    CONF_RECYCLING_CHECK_TIME,
    CONF_RECYCLING_HELPER,
    CONF_YARD_WASTE,
    DEFAULT_CARTS_OUT_MORNING_CHECK_TIME,
    DEFAULT_CARTS_OUT_NIGHT_CHECK_TIME,
    DEFAULT_GARBAGE_CHECK_TIME,
    DEFAULT_RECYCLING_CHECK_TIME,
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
        self._store: Store = Store(
            hass, 1, f"{DOMAIN}.pickups.{entry.entry_id}"
        )
        self.pickup_state: dict = pickup_state.empty_state()

    # ------------------------------------------------ pickup detection

    @property
    def camera_entity(self) -> str | None:
        return self.entry.options.get(
            CONF_CAMERA_ENTITY, self.entry.data.get(CONF_CAMERA_ENTITY)
        )

    @property
    def garbage_check_time(self) -> str:
        return pickup_state.normalize_check_time(
            self.entry.options.get(
                CONF_GARBAGE_CHECK_TIME,
                self.entry.data.get(CONF_GARBAGE_CHECK_TIME),
            ),
            DEFAULT_GARBAGE_CHECK_TIME,
        )

    @property
    def recycling_check_time(self) -> str:
        return pickup_state.normalize_check_time(
            self.entry.options.get(
                CONF_RECYCLING_CHECK_TIME,
                self.entry.data.get(CONF_RECYCLING_CHECK_TIME),
            ),
            DEFAULT_RECYCLING_CHECK_TIME,
        )

    def check_time(self, waste_type: str) -> str:
        if waste_type == "recycling":
            return self.recycling_check_time
        return self.garbage_check_time

    @property
    def carts_out_night_check_time(self) -> str:
        return pickup_state.normalize_check_time(
            self.entry.options.get(
                CONF_CARTS_OUT_NIGHT_CHECK_TIME,
                self.entry.data.get(CONF_CARTS_OUT_NIGHT_CHECK_TIME),
            ),
            DEFAULT_CARTS_OUT_NIGHT_CHECK_TIME,
        )

    @property
    def carts_out_morning_check_time(self) -> str:
        return pickup_state.normalize_check_time(
            self.entry.options.get(
                CONF_CARTS_OUT_MORNING_CHECK_TIME,
                self.entry.data.get(
                    CONF_CARTS_OUT_MORNING_CHECK_TIME
                ),
            ),
            DEFAULT_CARTS_OUT_MORNING_CHECK_TIME,
        )

    def cart_out_helper_entity(self, waste_type: str) -> str | None:
        """Optional input_boolean mirrored with cart-out state."""
        key = (
            CONF_RECYCLING_CART_OUT_HELPER
            if waste_type == "recycling"
            else CONF_GARBAGE_CART_OUT_HELPER
        )
        return self.entry.options.get(key, self.entry.data.get(key))

    def helper_cart_out_verified(
        self, waste_type: str, today: date
    ) -> bool:
        helper = self.cart_out_helper_entity(waste_type)
        if not helper:
            return False
        state = self.hass.states.get(helper)
        if state is None:
            return False
        last_changed = dt_util.as_local(state.last_changed).date()
        return pickup_state.helper_cart_out_counts(
            state.state, last_changed, today
        )

    def helper_entity(self, waste_type: str) -> str | None:
        """Optional input_boolean mirrored with this type's state."""
        key = (
            CONF_RECYCLING_HELPER
            if waste_type == "recycling"
            else CONF_GARBAGE_HELPER
        )
        return self.entry.options.get(key, self.entry.data.get(key))

    def helper_picked_up_today(self, waste_type: str, today: date) -> bool:
        helper = self.helper_entity(waste_type)
        if not helper:
            return False
        state = self.hass.states.get(helper)
        if state is None:
            return False
        last_changed = dt_util.as_local(state.last_changed).date()
        return pickup_state.helper_counts_today(
            state.state, last_changed, today
        )

    async def _async_set_helper(
        self, waste_type: str, picked_up: bool
    ) -> None:
        await self._async_set_helper_entity(
            self.helper_entity(waste_type), picked_up
        )

    async def _async_set_cart_out_helper(
        self, waste_type: str, out: bool
    ) -> None:
        await self._async_set_helper_entity(
            self.cart_out_helper_entity(waste_type), out
        )

    async def _async_set_helper_entity(
        self, helper: str | None, on: bool
    ) -> None:
        if not helper:
            return
        try:
            await self.hass.services.async_call(
                "input_boolean",
                "turn_on" if on else "turn_off",
                {"entity_id": helper},
                blocking=True,
            )
        except Exception as err:  # noqa: BLE001 - mirroring is best-effort
            _LOGGER.warning(
                "Could not mirror state to %s: %s", helper, err
            )

    async def async_load_pickup_state(self) -> None:
        """Load persisted pickup marks; refresh entities at midnight
        so a picked-up sensor auto-resets when its day passes."""
        self.pickup_state = pickup_state.normalize_state(
            await self._store.async_load()
        )

        @callback
        def _midnight(_now: datetime) -> None:
            # Auto-reset mirrored helpers so "on" always means today.
            for waste_type in pickup_state.PICKUP_TYPES:
                self.hass.async_create_task(
                    self._async_set_helper(waste_type, False)
                )
                self.hass.async_create_task(
                    self._async_set_cart_out_helper(waste_type, False)
                )
            self.async_update_listeners()

        self.entry.async_on_unload(
            async_track_time_change(
                self.hass, _midnight, hour=0, minute=0, second=5
            )
        )

        helpers = {
            helper: waste_type
            for waste_type in pickup_state.PICKUP_TYPES
            if (helper := self.helper_entity(waste_type))
        }
        cart_out_helpers = {
            helper: waste_type
            for waste_type in pickup_state.PICKUP_TYPES
            if (helper := self.cart_out_helper_entity(waste_type))
        }
        if helpers or cart_out_helpers:

            @callback
            def _helper_changed(event: Event) -> None:
                entity_id = event.data["entity_id"]
                new_state = event.data.get("new_state")
                if new_state is None:
                    return
                if entity_id in helpers:
                    self.hass.async_create_task(
                        self._async_helper_changed(
                            helpers[entity_id],
                            new_state.state == "on",
                        )
                    )
                elif entity_id in cart_out_helpers:
                    self.hass.async_create_task(
                        self._async_cart_out_helper_changed(
                            cart_out_helpers[entity_id],
                            new_state.state == "on",
                        )
                    )

            self.entry.async_on_unload(
                async_track_state_change_event(
                    self.hass,
                    list(helpers) + list(cart_out_helpers),
                    _helper_changed,
                )
            )

    async def _async_helper_changed(
        self, waste_type: str, picked_up: bool
    ) -> None:
        """Sync an external helper toggle into the stored state.

        Guards keep this from fighting the service path: a helper
        turned on by mark_picked_up finds today's record already
        present and does nothing, and a helper turned off by
        reset_pickups/midnight finds no current picked-up record.
        """
        today = dt_util.now().date()
        record = self.pickup_state.get(waste_type)
        current = (
            record
            if record
            and record.get("collection_date") == today.isoformat()
            else None
        )
        if picked_up:
            if current and current.get("picked_up"):
                return
            await self.async_mark_picked_up(
                waste_type, picked_up=True, source="helper"
            )
        elif current and current.get("picked_up"):
            await self.async_mark_picked_up(
                waste_type, picked_up=False, source="helper"
            )

    async def _async_cart_out_helper_changed(
        self, waste_type: str, out: bool
    ) -> None:
        """Sync an external cart-out helper toggle into stored state.

        Loop guards mirror the picked-up path. A helper turned off
        by the midnight reset after a night-before check is ignored:
        that record was detected yesterday and must survive into
        collection morning (the stored record carries the state).
        """
        today = dt_util.now().date()
        record = pickup_state.cart_out_record(
            self.pickup_state, waste_type, today
        )
        if out:
            if record and record.get("out"):
                return
            await self.async_mark_cart_out(
                waste_type, out=True, source="helper"
            )
        elif record and record.get("out"):
            detected = str(record.get("detected_at") or "")
            now = dt_util.now()
            if detected[:10] < today.isoformat() and now.hour == 0 \
                    and now.minute < 2:
                return  # midnight reset, not a not-out check
            await self.async_mark_cart_out(
                waste_type, out=False, source="helper"
            )

    def _pickup_dates(
        self, waste_type: str, today: date
    ) -> list[date]:
        dates: list[date] = []
        if self.data is not None:
            dates.extend(
                pickup.actual
                for pickup in self.data.pickups
                if pickup.waste_type == waste_type
            )
            # upcoming_pickups only looks forward; also derive the
            # past few weeks so a late detection can still land on
            # the collection it saw.
            data = self.entry.data
            past = upcoming_pickups(
                int(data[CONF_COLLECTION_WEEKDAY]),
                date.fromisoformat(data[CONF_RECYCLING_ANCHOR]),
                self.data.holidays,
                today - timedelta(days=28),
                organics=False,
                yard_waste=False,
                horizon_days=28,
            )
            dates.extend(
                pickup.actual
                for pickup in past
                if pickup.waste_type == waste_type
                and pickup.actual <= today
            )
        return dates

    def cart_out_collection_date_for(
        self, waste_type: str, detected: datetime
    ) -> date:
        """Collection a carts-out check at `detected` belongs to."""
        return pickup_state.resolve_cart_out_collection_date(
            self._pickup_dates(waste_type, detected.date()),
            waste_type,
            detected.date(),
            detected.hour,
        )

    async def async_mark_cart_out(
        self,
        waste_type: str,
        out: bool = True,
        detected_at: datetime | None = None,
        source: str = "service",
    ) -> None:
        detected = detected_at or dt_util.now()
        if detected.tzinfo is None:
            detected = detected.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        collection_date = self.cart_out_collection_date_for(
            waste_type, detected
        )
        self.pickup_state = pickup_state.mark_cart_out(
            self.pickup_state,
            waste_type,
            out,
            collection_date,
            detected.isoformat(),
            source,
        )
        await self._store.async_save(self.pickup_state)
        self.async_update_listeners()
        # Mirror to the helper for upcoming/current collections;
        # midnight reset turns it off and the record carries state.
        if collection_date >= dt_util.now().date():
            await self._async_set_cart_out_helper(waste_type, out)

    def collection_date_for(self, waste_type: str, today: date) -> date:
        """Collection date a mark made today belongs to."""
        return pickup_state.resolve_collection_date(
            self._pickup_dates(waste_type, today), waste_type, today
        )

    async def async_mark_picked_up(
        self,
        waste_type: str,
        picked_up: bool = True,
        detected_at: datetime | None = None,
        source: str = "service",
    ) -> None:
        detected = detected_at or dt_util.now()
        if detected.tzinfo is None:
            detected = detected.replace(tzinfo=dt_util.DEFAULT_TIME_ZONE)
        collection_date = self.collection_date_for(
            waste_type, detected.date()
        )
        self.pickup_state = pickup_state.mark_picked_up(
            self.pickup_state,
            waste_type,
            picked_up,
            collection_date,
            detected.isoformat(),
            source,
        )
        await self._store.async_save(self.pickup_state)
        self.async_update_listeners()
        # The helper means "picked up today"; only mirror marks whose
        # collection is today (not backdated detections).
        if collection_date == dt_util.now().date():
            await self._async_set_helper(waste_type, picked_up)

    async def async_reset_pickups(
        self, waste_type: str | None = None
    ) -> None:
        self.pickup_state = pickup_state.reset_pickups(
            self.pickup_state, waste_type
        )
        await self._store.async_save(self.pickup_state)
        self.async_update_listeners()
        types = (
            (waste_type,) if waste_type else pickup_state.PICKUP_TYPES
        )
        for reset_type in types:
            await self._async_set_helper(reset_type, False)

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
