"""Config flow: collection day + a known recycling date."""
from __future__ import annotations

from datetime import date

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers import selector

from .const import (
    CONF_COLLECTION_WEEKDAY,
    CONF_ORGANICS,
    CONF_RECYCLING_ANCHOR,
    CONF_YARD_WASTE,
    DOMAIN,
    WEEKDAYS,
)


class SlpTrashConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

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
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )
