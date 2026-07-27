"""Privacy-safe diagnostics for Changsha Water."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from . import ChangshaWaterConfigEntry
from .const import (
    CONF_METER_NUMBER,
    CONF_SYNC_SNAPSHOT,
    CONF_TOKEN,
    CONF_USER_ID,
)

TO_REDACT = {
    CONF_METER_NUMBER,
    CONF_USER_ID,
    CONF_TOKEN,
    CONF_SYNC_SNAPSHOT,
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: ChangshaWaterConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics without account identifiers or usage values."""
    runtime = entry.runtime_data
    today = runtime.ledger.current_day(dt_util.now().date())
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "balance_endpoint_available": runtime.balance_coordinator.last_update_success,
        "ledger": {
            "has_balance_baseline": runtime.ledger.last_balance is not None,
            "has_unit_price": runtime.ledger.unit_price is not None,
            "has_tracked_total_water": (runtime.ledger.tracked_total_water is not None),
            "has_tracked_total_cost": runtime.ledger.tracked_total_cost is not None,
            "has_authoritative_anchor": (
                runtime.ledger.last_authoritative_total is not None
            ),
            "has_manual_sync": runtime.ledger.last_details_at is not None,
            "retained_day_count": len(runtime.ledger.days),
            "today_recharge_events": today.recharge_events,
            "today_balance_adjustments": today.balance_adjustments,
        },
    }
