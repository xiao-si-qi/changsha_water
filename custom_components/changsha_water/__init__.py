"""Changsha Water Home Assistant integration."""

from __future__ import annotations

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import ChangshaWaterApi
from .const import (
    CONF_METER_NUMBER,
    CONF_PASSWORD,
    CONF_UPDATE_INTERVAL,
    CONF_USERNAME,
    DEFAULT_UPDATE_INTERVAL_MINUTES,
    DOMAIN,
)
from .coordinator import ChangshaWaterCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]

ChangshaWaterConfigEntry = ConfigEntry["ChangshaWaterCoordinator"]


async def async_setup_entry(
    hass: HomeAssistant, entry: ChangshaWaterConfigEntry
) -> bool:
    """登录并启动轮询。"""
    api = ChangshaWaterApi(
        async_get_clientsession(hass),
        str(entry.data[CONF_USERNAME]),
        str(entry.data[CONF_PASSWORD]),
    )
    coordinator = ChangshaWaterCoordinator(
        hass,
        api,
        str(entry.data[CONF_METER_NUMBER]),
        timedelta(
            minutes=int(
                entry.options.get(
                    CONF_UPDATE_INTERVAL, DEFAULT_UPDATE_INTERVAL_MINUTES
                )
            )
        ),
    )
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: ChangshaWaterConfigEntry
) -> bool:
    """卸载平台。"""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_reload_entry(
    hass: HomeAssistant, entry: ChangshaWaterConfigEntry
) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
