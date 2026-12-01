"""抄表计算逻辑的单元测试（不需要 Home Assistant）。"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

import pytest

from cw.api import Reading
from cw.usage import (
    last_day_usage,
    latest_reading,
    reading_span,
)


def _series(values: list[str]) -> list[Reading]:
    start = date(2026, 1, 1)
    return [
        Reading(day=start + timedelta(days=i), reading=Decimal(v), usage=None)
        for i, v in enumerate(values)
    ]


def test_reading_span_uses_extremes() -> None:
    readings = _series(["17.26", "17.44", "17.30", "49.80"])
    assert reading_span(readings) == Decimal("32.54")


def test_reading_span_empty() -> None:
    assert reading_span([]) is None


def test_latest_reading() -> None:
    assert latest_reading(_series(["1.0", "1.2", "1.1"])) == Decimal("1.2")
    assert latest_reading([]) is None


def test_last_day_usage_uses_two_most_recent_days() -> None:
    readings = _series(["49.80", "49.83"])
    assert last_day_usage(readings) == Decimal("0.03")


def test_last_day_usage_ignores_meter_reset() -> None:
    readings = _series(["49.80", "0.10"])
    assert last_day_usage(readings) is None


def test_last_day_usage_needs_two_records() -> None:
    assert last_day_usage(_series(["49.80"])) is None
    assert last_day_usage([]) is None


def test_last_day_usage_drops_duplicate_days() -> None:
    day = date(2026, 3, 1)
    readings = [
        Reading(day=day, reading=Decimal("10.0"), usage=None),
        Reading(day=day + timedelta(days=1), reading=Decimal("10.4"), usage=None),
        Reading(day=day + timedelta(days=1), reading=Decimal("10.5"), usage=None),
    ]
    assert last_day_usage(readings) == Decimal("0.5")
