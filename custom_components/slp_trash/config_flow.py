"""Config flow: collection day + a known recycling date.

Pickup-detection settings (camera entity + check times) are optional
and live in entry options, so entries created before 1.1.0 keep
working with defaults and can set them later via the options flow.
"""
from __future__ import annotations

from datetime import date

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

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
    WEEKDAYS,
)
from .pickup_state import normalize_check_time


def _optional_entity_field(key: str, current: dict):
    value = current.get(key)
    if value:
        return vol.Optional(key, description={"suggested_value": value})
    return vol.Optional(key)


def _detection_schema(current: dict) -> dict:
    """Camera, helper + check-time fields, prefilled from options."""
    return {
        _optional_entity_field(
            CONF_CAMERA_ENTITY, current
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="camera")
        ),
        _optional_entity_field(
            CONF_GARBAGE_HELPER, current
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="input_boolean")
        ),
        _optional_entity_field(
            CONF_RECYCLING_HELPER, current
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="input_boolean")
        ),
        _optional_entity_field(
            CONF_GARBAGE_CART_OUT_HELPER, current
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="input_boolean")
        ),
        _optional_entity_field(
            CONF_RECYCLING_CART_OUT_HELPER, current
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="input_boolean")
        ),
        vol.Required(
            CONF_GARBAGE_CHECK_TIME,
            default=normalize_check_time(
                current.get(CONF_GARBAGE_CHECK_TIME),
                DEFAULT_GARBAGE_CHECK_TIME,
            )
            + ":00",
        ): selector.TimeSelector(),
        vol.Required(
            CONF_RECYCLING_CHECK_TIME,
            default=normalize_check_time(
                current.get(CONF_RECYCLING_CHECK_TIME),
                DEFAULT_RECYCLING_CHECK_TIME,
            )
            + ":00",
        ): selector.TimeSelector(),
        vol.Required(
            CONF_CARTS_OUT_NIGHT_CHECK_TIME,
            default=normalize_check_time(
                current.get(CONF_CARTS_OUT_NIGHT_CHECK_TIME),
                DEFAULT_CARTS_OUT_NIGHT_CHECK_TIME,
            )
            + ":00",
        ): selector.TimeSelector(),
        vol.Required(
            CONF_CARTS_OUT_MORNING_CHECK_TIME,
            default=normalize_check_time(
                current.get(CONF_CARTS_OUT_MORNING_CHECK_TIME),
                DEFAULT_CARTS_OUT_MORNING_CHECK_TIME,
            )
            + ":00",
        ): selector.TimeSelector(),
    }


def _detection_options(user_input: dict) -> dict:
    options = {
        CONF_GARBAGE_CHECK_TIME: normalize_check_time(
            user_input.get(CONF_GARBAGE_CHECK_TIME),
            DEFAULT_GARBAGE_CHECK_TIME,
        ),
        CONF_RECYCLING_CHECK_TIME: normalize_check_time(
            user_input.get(CONF_RECYCLING_CHECK_TIME),
            DEFAULT_RECYCLING_CHECK_TIME,
        ),
        CONF_CARTS_OUT_NIGHT_CHECK_TIME: normalize_check_time(
            user_input.get(CONF_CARTS_OUT_NIGHT_CHECK_TIME),
            DEFAULT_CARTS_OUT_NIGHT_CHECK_TIME,
        ),
        CONF_CARTS_OUT_MORNING_CHECK_TIME: normalize_check_time(
            user_input.get(CONF_CARTS_OUT_MORNING_CHECK_TIME),
            DEFAULT_CARTS_OUT_MORNING_CHECK_TIME,
        ),
    }
    for key in (
        CONF_CAMERA_ENTITY,
        CONF_GARBAGE_HELPER,
        CONF_RECYCLING_HELPER,
        CONF_GARBAGE_CART_OUT_HELPER,
        CONF_RECYCLING_CART_OUT_HELPER,
    ):
        if user_input.get(key):
            options[key] = user_input[key]
    return options


class SlpTrashConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return SlpTrashOptionsFlow()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            anchor = date.fromisoformat(user_input[CONF_RECYCLING_ANCHOR])
            weekday = WEEKDAYS.index(user_input[CONF_COLLECTION_WEEKDAY])
            if anchor.weekday() != weekday:
                errors[CONF_RECYCLING_ANCHOR] = "anchor_weekday_mismatch"
            else:
                await self.async_set_unique_id(
                    f"slp_trash_{weekday}_{anchor.isoformat()}"
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="St. Louis Park Trash",
                    data={
                        CONF_COLLECTION_WEEKDAY: weekday,
                        CONF_RECYCLING_ANCHOR: anchor.isoformat(),
                        CONF_ORGANICS: user_input[CONF_ORGANICS],
                        CONF_YARD_WASTE: user_input[CONF_YARD_WASTE],
                    },
                    options=_detection_options(user_input),
                )

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_COLLECTION_WEEKDAY, default="Friday"
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=WEEKDAYS,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(CONF_RECYCLING_ANCHOR): selector.DateSelector(),
                vol.Required(CONF_ORGANICS, default=True): bool,
                vol.Required(CONF_YARD_WASTE, default=True): bool,
                **_detection_schema({}),
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )


class SlpTrashOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(
                title="", data=_detection_options(user_input)
            )
        current = {**self.config_entry.data, **self.config_entry.options}
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(_detection_schema(current)),
        )
