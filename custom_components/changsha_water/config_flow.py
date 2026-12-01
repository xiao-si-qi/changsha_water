"""长沙水费配置流程：账号密码登录后选择水表。"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import ChangshaWaterApi, ChangshaWaterApiError, ChangshaWaterAuthError
from .const import (
    CONF_METER_NUMBER,
    CONF_PASSWORD,
    CONF_UPDATE_INTERVAL,
    CONF_USERNAME,
    DEFAULT_UPDATE_INTERVAL_MINUTES,
    DOMAIN,
    MAX_UPDATE_INTERVAL_MINUTES,
    MIN_UPDATE_INTERVAL_MINUTES,
    NAME,
)

_LOGGER = logging.getLogger(__name__)

CREDENTIALS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
    }
)


class ChangshaWaterConfigFlow(ConfigFlow, domain=DOMAIN):
    """处理首次添加与重新认证。"""

    VERSION = 1

    def __init__(self) -> None:
        self._username = ""
        self._password = ""
        self._meters: dict[str, str] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """收集账号密码并验证。"""
        errors: dict[str, str] = {}
        if user_input is not None:
            api = ChangshaWaterApi(
                async_get_clientsession(self.hass),
                user_input[CONF_USERNAME],
                user_input[CONF_PASSWORD],
            )
            try:
                await api.async_login()
                meters = await api.async_get_meters()
            except ChangshaWaterAuthError:
                errors["base"] = "invalid_auth"
            except ChangshaWaterApiError:
                errors["base"] = "cannot_connect"
            except Exception:  # noqa: BLE001 - 兜底避免流程崩掉
                _LOGGER.exception("长沙水费登录时出现未预期错误")
                errors["base"] = "unknown"
            else:
                self._username = user_input[CONF_USERNAME]
                self._password = user_input[CONF_PASSWORD]
                self._meters = {
                    meter.number: (
                        f"{meter.number}"
                        + (f"（{meter.location}）" if meter.location else "")
                        + (f" 余额 {meter.balance} 元" if meter.balance is not None else "")
                    )
                    for meter in meters
                }
                if len(self._meters) == 1:
                    return await self.async_step_meter(
                        {CONF_METER_NUMBER: next(iter(self._meters))}
                    )
                return await self.async_step_meter()

        return self.async_show_form(
            step_id="user", data_schema=CREDENTIALS_SCHEMA, errors=errors
        )

    async def async_step_meter(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """选择要接入的水表。"""
        if user_input is not None:
            meter_number = user_input[CONF_METER_NUMBER]
            await self.async_set_unique_id(f"{self._username}_{meter_number}")
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=f"{NAME} {meter_number}",
                data={
                    CONF_USERNAME: self._username,
                    CONF_PASSWORD: self._password,
                    CONF_METER_NUMBER: meter_number,
                },
            )

        return self.async_show_form(
            step_id="meter",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_METER_NUMBER): SelectSelector(
                        SelectSelectorConfig(
                            options=[{"value": k, "label": v} for k, v in self._meters.items()],
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        """登录态失效时重新输入密码。"""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """重新认证表单。"""
        errors: dict[str, str] = {}
        entry = self.hass.config_entries.async_get_entry(self.context["entry_id"])
        if entry is None:
            return self.async_abort(reason="unknown")

        if user_input is not None:
            username = user_input[CONF_USERNAME]
            password = user_input[CONF_PASSWORD]
            api = ChangshaWaterApi(
                async_get_clientsession(self.hass), username, password
            )
            try:
                await api.async_login()
            except ChangshaWaterAuthError:
                errors["base"] = "invalid_auth"
            except ChangshaWaterApiError:
                errors["base"] = "cannot_connect"
            else:
                self.hass.config_entries.async_update_entry(
                    entry,
                    data={
                        **entry.data,
                        CONF_USERNAME: username,
                        CONF_PASSWORD: password,
                    },
                )
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reauth_successful")

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "")
                    ): str,
                    vol.Required(CONF_PASSWORD): str,
                }
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry) -> OptionsFlow:
        return ChangshaWaterOptionsFlow(config_entry)


class ChangshaWaterOptionsFlow(OptionsFlow):
    """只暴露刷新间隔。"""

    def __init__(self, config_entry) -> None:
        self.config_entry = config_entry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        current = int(
            self.config_entry.options.get(
                CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES
            )
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_UPDATE_INTERVAL, default=current): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_UPDATE_INTERVAL_MINUTES,
                            max=MAX_UPDATE_INTERVAL_MINUTES,
                            step=5,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement="分钟",
                        )
                    )
                }
            ),
        )
