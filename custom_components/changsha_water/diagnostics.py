"""诊断信息导出。"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import ChangshaWaterConfigEntry
from .const import CONF_METER_NUMBER, CONF_UPDATE_INTERVAL, DOMAIN


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ChangshaWaterConfigEntry
) -> dict[str, Any]:
    """导出不含凭据的诊断数据。"""
    coordinator = entry.runtime_data
    snapshot = coordinator.data

    def _number(value: Any) -> Any:
        return None if value is None else str(value)

    return {
        "domain": DOMAIN,
        "meter_number": entry.data.get(CONF_METER_NUMBER),
        "update_interval_minutes": entry.options.get(CONF_UPDATE_INTERVAL),
        "last_update_success": coordinator.last_update_success,
        "snapshot": None
        if snapshot is None
        else {
            "reading": _number(snapshot.reading),
            "month_usage": _number(snapshot.month_usage),
            "year_usage": _number(snapshot.year_usage),
            "last_day_usage": _number(snapshot.last_day_usage),
            "unit_price": _number(snapshot.unit_price),
            "month_cost": _number(snapshot.month_cost),
            "balance": _number(snapshot.meter.balance),
            "device_type": snapshot.meter.device_type,
            "device_size": snapshot.meter.device_size,
            "record_count": snapshot.record_count,
        },
    }
