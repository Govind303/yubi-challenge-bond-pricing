"""Coupon schedule generation.

Dates are generated *backwards* from maturity, which is how most markets
define them: the maturity date fixes the day-of-month, and whatever is left
over at the front becomes a stub.
"""
from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from .errors import TermSheetError

VALID_FREQS = (1, 2, 3, 4, 6, 12)


def is_last_day_of_month(d: date) -> bool:
    return d.day == _cal.monthrange(d.year, d.month)[1]


def add_months(d: date, n: int, anchor_day: int, eom: bool) -> date:
    y, m0 = divmod(d.year * 12 + (d.month - 1) + n, 12)
    m = m0 + 1
    last = _cal.monthrange(y, m)[1]
    return date(y, m, last if eom else min(anchor_day, last))


@dataclass(frozen=True)
class Period:
    start: date          # unadjusted accrual start
    end: date            # unadjusted accrual end
    ref_start: date      # reference (regular) period, used by ACT/ACT ICMA
    ref_end: date
    units: Fraction      # length measured in regular-period units (regular == 1)
    long_stub: bool = False


def build_periods(dated: date, maturity: date, freq: int, eom: bool, stub: str) -> tuple[Period, ...]:
    if freq not in VALID_FREQS:
        raise TermSheetError(f"freq must divide 12 (got {freq})")
    if maturity <= dated:
        raise TermSheetError("maturity must be after the dated date")
    if stub not in ("short", "long"):
        raise TermSheetError("stub must be 'short' or 'long'")

    step = 12 // freq
    eom_flag = eom and is_last_day_of_month(maturity)

    grid = [maturity]                      # descending, stops once we pass the dated date
    k = 1
    while True:
        d = add_months(maturity, -k * step, maturity.day, eom_flag)
        if d <= dated:
            break
        grid.append(d)
        k += 1
    notional_start = d                     # last grid date on/before dated
    grid.reverse()
    bounds = [dated] + grid                # ascending, includes maturity

    has_stub = notional_start != dated
    periods: list[Period] = []
    for i in range(len(bounds) - 1):
        s, e = bounds[i], bounds[i + 1]
        if i == 0 and has_stub:
            periods.append(Period(s, e, notional_start, e,
                                  Fraction((e - s).days, (e - notional_start).days)))
        else:
            periods.append(Period(s, e, s, e, Fraction(1)))

    if has_stub and stub == "long" and len(periods) >= 2:
        first, second = periods[0], periods[1]
        # glue the stub onto the first regular period: stub-days + one full period
        units = Fraction(1) + first.units
        merged = Period(first.start, second.end, first.start, second.end, units, long_stub=True)
        periods = [merged] + periods[2:]

    return tuple(periods)
