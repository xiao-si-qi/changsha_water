"""Balance-driven coordinator for Changsha Water."""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import BalanceData, ChangshaWaterApiError, WaterDetails
from .const import DOMAIN

if TYPE_CHECKING:
    from . import ChangshaWaterRuntimeData

_LOGGER = logging.getLogger(__name__)


class BalanceCoordinator(DataUpdateCoordinator[BalanceData]):
    """Poll the token-free balance endpoint."""

    def __init__(
        self,
        hass: HomeAssistant,
        runtime: ChangshaWaterRuntimeData,
        update_interval: timedelta,
    ) -> None:
        self.runtime = runtime
        super().__init__(
            hass,
            _LOGGER,
            config_entry=runtime.entry,
            name=f"{DOMAIN}_balance",
            update_interval=update_interval,
            always_update=False,
        )

    async def _async_update_data(self) -> BalanceData:
        try:
            now = dt_util.now()
            data = await self.runtime.api.async_get_balance(now.date())
        except ChangshaWaterApiError as err:
            raise UpdateFailed(str(err)) from err

        self.runtime.ledger.apply_balance(
            data.balance,
            local_day=now.date(),
            observed_at=now,
        )
        self.runtime.schedule_save()
        return data


def apply_details_snapshot(
    runtime: ChangshaWaterRuntimeData,
    details: WaterDetails,
) -> None:
    """Apply a one-shot authenticated synchronization to the local ledger."""
    now = dt_util.now()
    runtime.ledger.apply_details(
        total_water=details.total_water,
        total_water_amount=details.total_water_amount,
        last_bill_water=details.last_bill_water,
        last_bill_amount=details.last_bill_amount,
        local_day=now.date(),
        observed_at=now,
    )


async def async_try_legacy_details_sync(
    runtime: ChangshaWaterRuntimeData,
) -> bool:
    """Consume a credential saved by 0.1.x without ever prompting on failure."""
    try:
        details = await runtime.api.async_get_details()
    except ChangshaWaterApiError as err:
        _LOGGER.debug(
            "Skipping one-time legacy detail synchronization (%s)",
            type(err).__name__,
        )
        return False

    apply_details_snapshot(runtime, details)
    return True
