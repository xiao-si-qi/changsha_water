"""Changsha Water Home Assistant integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.components import persistent_notification
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.storage import Store

from .api import ChangshaWaterApi, ChangshaWaterApiError, WaterDetails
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
    ISSUE_ID_PREFIX,
    NOTIFICATION_ID_PREFIX,
    REMOVED_ENTITY_KEYS,
    STORAGE_SAVE_DELAY_SECONDS,
    STORAGE_VERSION,
)
from .ledger import UsageLedger

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


@dataclass(slots=True)
class ChangshaWaterRuntimeData:
    """Runtime state for one private water account."""

    hass: HomeAssistant
    entry: ChangshaWaterConfigEntry
    api: ChangshaWaterApi
    ledger: UsageLedger
    store: Store[dict[str, Any]]
    balance_coordinator: Any = None

    @callback
    def schedule_save(self) -> None:
        """Persist ledger changes with write coalescing."""
        self.store.async_delay_save(self.ledger.as_dict, STORAGE_SAVE_DELAY_SECONDS)


ChangshaWaterConfigEntry = ConfigEntry[ChangshaWaterRuntimeData]


async def async_migrate_entry(
    hass: HomeAssistant,
    entry: ChangshaWaterConfigEntry,
) -> bool:
    """Migrate 0.1.x entries to the one-shot synchronization model."""
    if entry.version > 2:
        return False
    if entry.version < 2:
        options = dict(entry.options)
        options.pop("details_interval", None)
        hass.config_entries.async_update_entry(
            entry,
            options=options,
            version=2,
        )
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: ChangshaWaterConfigEntry
) -> bool:
    """Set up a balance-driven Changsha Water account."""
    from .coordinator import (
        BalanceCoordinator,
        apply_details_snapshot,
        async_try_legacy_details_sync,
    )

    retention_days = int(entry.options.get(CONF_RETENTION_DAYS, DEFAULT_RETENTION_DAYS))
    store = Store[dict[str, Any]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{entry.entry_id}",
        private=True,
        atomic_writes=True,
    )
    ledger = UsageLedger.from_dict(
        await store.async_load(), retention_days=retention_days
    )
    api = ChangshaWaterApi(
        async_get_clientsession(hass),
        str(entry.data[CONF_METER_NUMBER]),
        str(entry.data[CONF_USER_ID]),
        str(entry.data.get(CONF_TOKEN, "")),
    )
    runtime = ChangshaWaterRuntimeData(
        hass=hass,
        entry=entry,
        api=api,
        ledger=ledger,
        store=store,
    )
    entry.runtime_data = runtime

    runtime.balance_coordinator = BalanceCoordinator(
        hass,
        runtime,
        timedelta(
            minutes=int(
                entry.options.get(
                    CONF_BALANCE_INTERVAL,
                    DEFAULT_BALANCE_INTERVAL_MINUTES,
                )
            )
        ),
    )
    await runtime.balance_coordinator.async_config_entry_first_refresh()

    snapshot = entry.data.get(CONF_SYNC_SNAPSHOT)
    synchronized = False
    if isinstance(snapshot, dict):
        try:
            apply_details_snapshot(
                runtime,
                WaterDetails.from_sync_snapshot(snapshot),
            )
            synchronized = True
        except ChangshaWaterApiError as err:
            _LOGGER.debug(
                "Ignoring an invalid one-shot synchronization snapshot (%s)",
                type(err).__name__,
            )
    elif entry.data.get(CONF_TOKEN):
        # Upgrade path from 0.1.x: try its saved token exactly once and never
        # create a notification or reauthentication flow if it has expired.
        synchronized = await async_try_legacy_details_sync(runtime)

    if synchronized:
        await store.async_save(ledger.as_dict())

    # Tokens are input-only. A flow snapshot is consumed once and then removed.
    if CONF_TOKEN in entry.data or CONF_SYNC_SNAPSHOT in entry.data:
        cleaned_data = dict(entry.data)
        cleaned_data.pop(CONF_TOKEN, None)
        cleaned_data.pop(CONF_SYNC_SNAPSHOT, None)
        hass.config_entries.async_update_entry(entry, data=cleaned_data)

    _async_cleanup_removed_entities(hass, entry)
    _async_clear_legacy_token_notice(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: ChangshaWaterConfigEntry
) -> bool:
    """Unload a config entry and flush its private ledger."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.store.async_save(entry.runtime_data.ledger.as_dict())
    return unload_ok


async def async_remove_entry(
    hass: HomeAssistant, entry: ChangshaWaterConfigEntry
) -> None:
    """Remove private ledger data and any legacy account notice."""
    store = Store[dict[str, Any]](
        hass,
        STORAGE_VERSION,
        f"{DOMAIN}.{entry.entry_id}",
        private=True,
        atomic_writes=True,
    )
    await store.async_remove()
    _async_clear_legacy_token_notice(hass, entry)


def _async_cleanup_removed_entities(
    hass: HomeAssistant,
    entry: ChangshaWaterConfigEntry,
) -> None:
    """Remove registry entries for sensors retired in 0.2.0."""
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity.platform != DOMAIN:
            continue
        if any(entity.unique_id.endswith(f"_{key}") for key in REMOVED_ENTITY_KEYS):
            registry.async_remove(entity.entity_id)


def _async_clear_legacy_token_notice(
    hass: HomeAssistant,
    entry: ChangshaWaterConfigEntry,
) -> None:
    """Dismiss token warnings created by versions before 0.2.0."""
    persistent_notification.async_dismiss(
        hass,
        f"{NOTIFICATION_ID_PREFIX}_{entry.entry_id}",
    )
    ir.async_delete_issue(
        hass,
        DOMAIN,
        f"{ISSUE_ID_PREFIX}_{entry.entry_id}",
    )
