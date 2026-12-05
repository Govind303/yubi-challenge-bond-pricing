"""Business-day calendar + date adjustment.

We deliberately don't ship real holiday tables - a production system would
pull those from a reference-data service. A calendar is just "weekends plus
whatever holidays you hand me".
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from enum import Enum


class BDC(str, Enum):
    NONE = "none"
    FOLLOWING = "following"
    MOD_FOLLOWING = "modified_following"
    PRECEDING = "preceding"


@dataclass(frozen=True)
class Calendar:
    name: str = "WEEKENDS"
    holidays: frozenset[date] = frozenset()

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def _roll(self, d: date, step: int) -> date:
        while not self.is_business_day(d):
            d += timedelta(days=step)
        return d

    def adjust(self, d: date, bdc: BDC) -> date:
        if bdc is BDC.NONE or self.is_business_day(d):
            return d
        if bdc is BDC.FOLLOWING:
            return self._roll(d, 1)
        if bdc is BDC.PRECEDING:
            return self._roll(d, -1)
        if bdc is BDC.MOD_FOLLOWING:
            nxt = self._roll(d, 1)
            # never let "following" hop into the next month
            return nxt if nxt.month == d.month else self._roll(d, -1)
        raise ValueError(f"unknown business day convention {bdc!r}")

    def add_business_days(self, d: date, n: int) -> date:
        step = 1 if n >= 0 else -1
        remaining = abs(n)
        while remaining:
            d += timedelta(days=step)
            if self.is_business_day(d):
                remaining -= 1
        return d
