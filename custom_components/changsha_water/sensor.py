"""长沙水费传感器。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import ChangshaWaterConfigEntry
from .api import Meter
from .const import DOMAIN
from .coordinator import ChangshaWaterCoordinator, WaterSnapshot
from .entity import device_info, meter_fingerprint


@dataclass(frozen=True, kw_only=True)
class ChangshaWaterSensorDescription(SensorEntityDescription):
    """带取值函数的实体描述。"""

    value_fn: Callable[[WaterSnapshot], Decimal | str | None]


def _price(snapshot: WaterSnapshot) -> Decimal | None:
    return snapshot.unit_price


SENSORS: tuple[ChangshaWaterSensorDescription, ...] = (
    ChangshaWaterSensorDescription(
        key="meter_reading",
        translation_key="meter_reading",
        name="水表读数",
        icon="mdi:counter",
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=2,
        value_fn=lambda s: s.reading,
    ),
    ChangshaWaterSensorDescription(
        key="month_usage",
        translation_key="month_usage",
        name="本月用水量",
        icon="mdi:water",
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda s: s.month_usage,
    ),
    ChangshaWaterSensorDescription(
        key="year_usage",
        translation_key="year_usage",
        name="本年用水量",
        icon="mdi:water-outline",
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda s: s.year_usage,
    ),
    ChangshaWaterSensorDescription(
        key="last_day_usage",
        translation_key="last_day_usage",
        name="最近一日用水量",
        icon="mdi:water-check",
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda s: s.last_day_usage,
    ),
    ChangshaWaterSensorDescription(
        key="balance",
        translation_key="balance",
        name="水费余额",
        icon="mdi:cash",
        native_unit_of_measurement="元",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda s: s.meter.balance,
    ),
    ChangshaWaterSensorDescription(
        key="month_cost",
        translation_key="month_cost",
        name="本月水费",
        icon="mdi:cash-multiple",
        native_unit_of_measurement="元",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda s: s.month_cost,
    ),
    ChangshaWaterSensorDescription(
        key="unit_price",
        translation_key="unit_price",
        name="推算水价",
        icon="mdi:tag",
        native_unit_of_measurement="元/m³",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=4,
        value_fn=_price,
    ),
    ChangshaWaterSensorDescription(
        key="last_update",
        translation_key="last_update",
        name="数据更新时间",
        icon="mdi:clock-check-outline",
        # 用本地时间字符串而不是 timestamp：这样设备「活动」里显示的是
        # 2026-12-01 22:35:08，而不是 ISO 的 UTC 串，与新奥燃气集成保持一致。
        value_fn=lambda s: dt_util.as_local(s.updated_at).strftime("%Y-%m-%d %H:%M:%S"),
    ),
    ChangshaWaterSensorDescription(
        key="meter_type",
        translation_key="meter_type",
        name="水表类型",
        icon="mdi:gauge",
        value_fn=lambda s: s.meter.device_type,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChangshaWaterConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """按描述批量创建实体。"""
    coordinator = entry.runtime_data
    async_add_entities(
        ChangshaWaterSensor(coordinator, entry, description)
        for description in SENSORS
    )


class ChangshaWaterSensor(CoordinatorEntity[ChangshaWaterCoordinator], SensorEntity):
    """一个水费指标。"""

    _attr_has_entity_name = True
    entity_description: ChangshaWaterSensorDescription

    def __init__(
        self,
        coordinator: ChangshaWaterCoordinator,
        entry: ChangshaWaterConfigEntry,
        description: ChangshaWaterSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{meter_fingerprint(entry)}_{description.key}"
        self._attr_device_info = device_info(entry)

    @property
    def native_value(self) -> Any:
        if self.coordinator.data is None:
            return None
        return self.entity_description.value_fn(self.coordinator.data)
