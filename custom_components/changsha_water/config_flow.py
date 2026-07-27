"""Config flow for Changsha Water."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.util import dt as dt_util

from .api import (
    ChangshaWaterApi,
    ChangshaWaterApiError,
    ChangshaWaterAuthError,
    ChangshaWaterMeterNotFound,
    WaterDetails,
)
from .const import (
    CONF_BALANCE_INTERVAL,
    CONF_METER_NUMBER,
    CONF_RETENTION_DAYS,
    CONF_SYNC_SNAPSHOT,
    CONF_TOKEN,
    CONF_USER_ID,
    DEFAULT_BALANCE_INTERVAL_MINUTES,
    DEFAULT_RETENTION_DAYS,
    DOMAIN,
    MAX_BALANCE_INTERVAL_MINUTES,
    MAX_RETENTION_DAYS,
    MIN_BALANCE_INTERVAL_MINUTES,
    MIN_RETENTION_DAYS,
)


def _credentials_schema() -> vol.Schema:
    """Return the initial schema without private defaults."""
    return vol.Schema(
        {
            vol.Required(CONF_METER_NUMBER): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            ),
            vol.Required(CONF_USER_ID): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            ),
            vol.Required(CONF_TOKEN): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


def _sync_schema(saved_user_id: str) -> vol.Schema:
    """Return a manual synchronization schema with the saved user ID."""
    return vol.Schema(
        {
            vol.Required(CONF_USER_ID, default=saved_user_id): TextSelector(
                TextSelectorConfig(type=TextSelectorType.TEXT)
            ),
            vol.Required(CONF_TOKEN): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            ),
        }
    )


def _normalize(
    data: Mapping[str, Any],
    *,
    meter_number: str | None = None,
) -> dict[str, str]:
    """Strip fields and enforce basic privacy-safe validation."""
    normalized = {
        CONF_METER_NUMBER: str(
            meter_number
            if meter_number is not None
            else data.get(CONF_METER_NUMBER, "")
        ).strip(),
        CONF_USER_ID: str(data.get(CONF_USER_ID, "")).strip(),
        CONF_TOKEN: str(data.get(CONF_TOKEN, "")).strip(),
    }
    if (
        not normalized[CONF_METER_NUMBER]
        or not normalized[CONF_USER_ID].isdigit()
        or not normalized[CONF_TOKEN]
    ):
        raise ValueError
    return normalized


def _private_unique_id(meter_number: str) -> str:
    """Hash the meter number so registry metadata does not expose it."""
    return hashlib.sha256(meter_number.encode()).hexdigest()


def _masked_title(meter_number: str) -> str:
    """Return a useful title without exposing the full meter number."""
    suffix = "****" if len(meter_number) <= 4 else f"****{meter_number[-4:]}"
    return f"长沙水费 {suffix}"


async def _async_validate(hass: Any, data: dict[str, str]) -> WaterDetails:
    """Validate both endpoints and return the one-shot synchronization data."""
    api = ChangshaWaterApi(
        async_get_clientsession(hass),
        data[CONF_METER_NUMBER],
        data[CONF_USER_ID],
        data[CONF_TOKEN],
    )
    await api.async_get_balance(dt_util.now().date())
    return await api.async_get_details()


class ChangshaWaterConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle initial setup and user-initiated synchronization."""

    VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up a water account and capture its initial detail anchor."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                data = _normalize(user_input)
                details = await _async_validate(self.hass, data)
            except ValueError:
                errors["base"] = "invalid_input"
            except ChangshaWaterAuthError:
                errors["base"] = "invalid_auth"
            except ChangshaWaterMeterNotFound:
                errors["base"] = "meter_not_found"
            except ChangshaWaterApiError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(
                    _private_unique_id(data[CONF_METER_NUMBER])
                )
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=_masked_title(data[CONF_METER_NUMBER]),
                    data={
                        CONF_METER_NUMBER: data[CONF_METER_NUMBER],
                        CONF_USER_ID: data[CONF_USER_ID],
                        CONF_SYNC_SNAPSHOT: details.as_sync_snapshot(),
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_credentials_schema(),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Synchronize the ledger with a freshly captured token."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            try:
                data = _normalize(
                    user_input,
                    meter_number=str(entry.data[CONF_METER_NUMBER]),
                )
                details = await _async_validate(self.hass, data)
            except ValueError:
                errors["base"] = "invalid_input"
            except ChangshaWaterAuthError:
                errors["base"] = "invalid_auth"
            except ChangshaWaterMeterNotFound:
                errors["base"] = "meter_not_found"
            except ChangshaWaterApiError:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(
                    _private_unique_id(data[CONF_METER_NUMBER])
                )
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_USER_ID: data[CONF_USER_ID],
                        CONF_SYNC_SNAPSHOT: details.as_sync_snapshot(),
                    },
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_sync_schema(str(entry.data[CONF_USER_ID])),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        config_entry: Any,
    ) -> ChangshaWaterOptionsFlow:
        """Return polling/retention options."""
        return ChangshaWaterOptionsFlow()


class ChangshaWaterOptionsFlow(OptionsFlowWithReload):
    """Configure balance polling and local history retention."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage integration options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_BALANCE_INTERVAL,
                    default=self.config_entry.options.get(
                        CONF_BALANCE_INTERVAL,
                        DEFAULT_BALANCE_INTERVAL_MINUTES,
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(
                        min=MIN_BALANCE_INTERVAL_MINUTES,
                        max=MAX_BALANCE_INTERVAL_MINUTES,
                    ),
                ),
                vol.Required(
                    CONF_RETENTION_DAYS,
                    default=self.config_entry.options.get(
                        CONF_RETENTION_DAYS,
                        DEFAULT_RETENTION_DAYS,
                    ),
                ): vol.All(
                    vol.Coerce(int),
                    vol.Range(
                        min=MIN_RETENTION_DAYS,
                        max=MAX_RETENTION_DAYS,
                    ),
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
