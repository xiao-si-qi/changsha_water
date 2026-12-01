"""数据协调器：登录后拉抄表明细，用抄见数差值算用量。"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import ChangshaWaterApi, ChangshaWaterApiError, Meter, Reading
from .usage import last_day_usage as calc_last_day_usage
from .usage import latest_reading, reading_span
from .const import CONF_METER_NUMBER, DOMAIN

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class WaterSnapshot:
    """一次刷新得到的全部可用数据。"""

    meter: Meter
    reading: Decimal | None  # 表底：区间内最大抄见数
    month_usage: Decimal | None
    year_usage: Decimal | None
    last_day_usage: Decimal | None  # 最近两条抄表记录之间用掉的水
    unit_price: Decimal | None
    month_cost: Decimal | None
    record_count: int
    updated_at: datetime  # 最近一次成功抓取的时间


def build_snapshot(
    meter: Meter,
    month_readings: list[Reading],
    year_readings: list[Reading],
    today: date,
    updated_at: datetime,
) -> WaterSnapshot:
    """把三个时间窗的抄表记录汇成一个快照。"""
    unit_price: Decimal | None = None
    if meter.last_water and meter.last_water > 0 and meter.last_amount is not None:
        unit_price = (meter.last_amount / meter.last_water).quantize(Decimal("0.0001"))

    month_usage = reading_span(month_readings)
    year_usage = reading_span(year_readings)

    # 抄表记录通常一天一条，因此只能算「最近两条记录之间」的用量。
    # 这条记录可能是今天的，也可能是昨天甚至几天前的。
    last_usage = calc_last_day_usage([*month_readings, *year_readings])

    month_cost: Decimal | None = None
    if month_usage is not None and unit_price is not None:
        month_cost = (month_usage * unit_price).quantize(Decimal("0.01"))

    return WaterSnapshot(
        meter=meter,
        reading=latest_reading(year_readings) or latest_reading(month_readings),
        month_usage=month_usage,
        year_usage=year_usage,
        last_day_usage=last_usage,
        unit_price=unit_price,
        month_cost=month_cost,
        record_count=len(year_readings),
        updated_at=updated_at,
    )


class ChangshaWaterCoordinator(DataUpdateCoordinator[WaterSnapshot]):
    """按配置间隔刷新水表数据。"""

    def __init__(
        self,
        hass: HomeAssistant,
        api: ChangshaWaterApi,
        meter_number: str,
        update_interval: timedelta,
    ) -> None:
        self.api = api
        self._configured_meter = meter_number.strip()
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_water",
            update_interval=update_interval,
            always_update=False,
        )

    async def _async_update_data(self) -> WaterSnapshot:
        today = dt_util.now().date()
        month_start = today.replace(day=1)
        year_start = today.replace(month=1, day=1)

        try:
            meters = await self.api.async_get_meters()
            meter = self._pick_meter(meters)
            month_readings = await self.api.async_get_readings(
                meter.number, month_start, today
            )
            year_readings = await self.api.async_get_readings(
                meter.number, year_start, today
            )
        except ChangshaWaterApiError as err:
            raise UpdateFailed(str(err)) from err

        return build_snapshot(
            meter, month_readings, year_readings, today, dt_util.utcnow()
        )

    def _pick_meter(self, meters: list[Meter]) -> Meter:
        if self._configured_meter:
            for meter in meters:
                if meter.number == self._configured_meter:
                    return meter
            raise UpdateFailed(f"账号下找不到水表 {self._configured_meter}")
        return meters[0]
