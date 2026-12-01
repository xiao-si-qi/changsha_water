"""纯计算逻辑：从抄表记录推导用量。

不依赖 Home Assistant，便于单独测试。
"""

from __future__ import annotations

from decimal import Decimal

from .api import Reading


def reading_span(readings: list[Reading]) -> Decimal | None:
    """区间用量 = 最大抄见数 - 最小抄见数。

    用极值而不是首尾，是为了在记录乱序或换表补录时仍然稳健。
    """
    if not readings:
        return None
    values = [item.reading for item in readings]
    return max(values) - min(values)


def latest_reading(readings: list[Reading]) -> Decimal | None:
    """当前表底：区间内最大的抄见数。"""
    if not readings:
        return None
    return max(item.reading for item in readings)


def last_day_usage(readings: list[Reading]) -> Decimal | None:
    """最近两条抄表记录之间用掉的水。

    抄表通常一天一条，「当日用量」无法在当天算出来，
    所以这里给的是最近一次抄表间隔的用量。换表导致的负值直接丢弃。
    """
    ordered = sorted(
        {item.day: item for item in readings}.values(), key=lambda item: item.day
    )
    if len(ordered) < 2:
        return None
    delta = ordered[-1].reading - ordered[-2].reading
    return delta if delta >= 0 else None
