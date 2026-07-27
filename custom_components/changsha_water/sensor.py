"""Focused sensors for Changsha Water."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from . import ChangshaWaterConfigEntry
from .coordinator import BalanceCoordinator
from .entity import compact_decimal, device_info, meter_fingerprint

CURRENCY = "CNY"
UNIT_PRICE = "CNY/m³"


@dataclass(frozen=True, kw_only=True)
class ChangshaWaterSensorDescription(SensorEntityDescription):
    """Describe a sensor and its value source."""

    value_fn: Callable[[ChangshaWaterConfigEntry], Any]


def _today(entry: ChangshaWaterConfigEntry) -> Any:
    return entry.runtime_data.ledger.current_day(dt_util.now().date())


SENSORS: tuple[ChangshaWaterSensorDescription, ...] = (
    ChangshaWaterSensorDescription(
        key="authoritative_total_water",
        translation_key="authoritative_total_water",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:counter",
        value_fn=lambda entry: compact_decimal(
            entry.runtime_data.ledger.last_authoritative_total,
            "0.001",
        ),
    ),
    ChangshaWaterSensorDescription(
        key="daily_cost",
        translation_key="daily_cost",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:cash-clock",
        value_fn=lambda entry: compact_decimal(_today(entry).cost, "0.01"),
    ),
    ChangshaWaterSensorDescription(
        key="daily_water",
        translation_key="daily_water",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:water-check-outline",
        value_fn=lambda entry: compact_decimal(_today(entry).water, "0.001"),
    ),
    ChangshaWaterSensorDescription(
        key="total_water_amount",
        translation_key="total_water_amount",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:cash-sync",
        value_fn=lambda entry: compact_decimal(
            entry.runtime_data.ledger.tracked_total_cost,
            "0.01",
        ),
    ),
    ChangshaWaterSensorDescription(
        key="unit_price",
        translation_key="unit_price",
        native_unit_of_measurement=UNIT_PRICE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:cash-multiple",
        value_fn=lambda entry: compact_decimal(
            entry.runtime_data.ledger.unit_price,
            "0.0001",
        ),
    ),
    ChangshaWaterSensorDescription(
        key="estimated_total_water",
        translation_key="estimated_total_water",
        device_class=SensorDeviceClass.WATER,
        native_unit_of_measurement=UnitOfVolume.CUBIC_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:water",
        value_fn=lambda entry: compact_decimal(
            entry.runtime_data.ledger.tracked_total_water,
            "0.001",
        ),
    ),
    ChangshaWaterSensorDescription(
        key="balance",
        translation_key="balance",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement=CURRENCY,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:wallet-outline",
        value_fn=lambda entry: compact_decimal(
            entry.runtime_data.balance_coordinator.data.balance
            if entry.runtime_data.balance_coordinator.data
            else None,
            "0.01",
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChangshaWaterConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the seven focused water sensors."""
    async_add_entities(
        ChangshaWaterSensor(entry, description) for description in SENSORS
    )


class ChangshaWaterSensor(CoordinatorEntity[BalanceCoordinator], SensorEntity):
    """Representation of one water account sensor."""

    _attr_has_entity_name = True
    entity_description: ChangshaWaterSensorDescription

    def __init__(
        self,
        entry: ChangshaWaterConfigEntry,
        description: ChangshaWaterSensorDescription,
    ) -> None:
        super().__init__(entry.runtime_data.balance_coordinator)
        self.entry = entry
        self.entity_description = description
        self._attr_unique_id = f"{meter_fingerprint(entry)}_{description.key}"
        self._attr_device_info = device_info(entry)

    @property
    def native_value(self) -> Any:
        """Return an in-memory value only."""
        return self.entity_description.value_fn(self.entry)
