"""Day-count conventions.

Everything returns an exact ``Fraction``. We only drop to float at the very
last moment (inside the pricing loop), so two runs - or two machines - can
never disagree because of how a year fraction was rounded.
"""
from __future__ import annotations

import calendar as _cal
from datetime import date
from enum import Enum
from fractions import Fraction


class DayCount(str, Enum):
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360_US = "30/360US"      # a.k.a. Bond Basis / NASD, with the Feb rules
    THIRTY_E_360 = "30E/360"        # Eurobond basis
    ACT_ACT_ISDA = "ACT/ACT_ISDA"
    ACT_ACT_ICMA = "ACT/ACT_ICMA"   # needs the reference (regular) period


def _is_last_feb(d: date) -> bool:
    return d.month == 2 and d.day == _cal.monthrange(d.year, 2)[1]


def days_30_360_us(d1: date, d2: date) -> int:
    """30/360 US (NASD). Order of the rules matters - Feb handling goes first."""
    day1, day2 = d1.day, d2.day
    if _is_last_feb(d1) and _is_last_feb(d2):
        day2 = 30
    if _is_last_feb(d1):
        day1 = 30
    if day2 == 31 and day1 >= 30:
        day2 = 30
    if day1 == 31:
        day1 = 30
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (day2 - day1)


def days_30e_360(d1: date, d2: date) -> int:
    day1, day2 = min(d1.day, 30), min(d2.day, 30)
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (day2 - day1)


def _days_in_year(y: int) -> int:
    return 366 if _cal.isleap(y) else 365


def year_fraction(
    dc: DayCount,
    start: date,
    end: date,
    ref_start: date | None = None,
    ref_end: date | None = None,
    freq: int | None = None,
) -> Fraction:
    """Exact year fraction between two dates under ``dc``.

    ``ref_start/ref_end/freq`` are only used by ACT/ACT ICMA, where the answer
    depends on the length of the *regular* coupon period the dates sit in.
    """
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    if end == start:
        return Fraction(0)

    if dc is DayCount.ACT_360:
        return Fraction((end - start).days, 360)
    if dc is DayCount.ACT_365F:
        return Fraction((end - start).days, 365)
    if dc is DayCount.THIRTY_360_US:
        return Fraction(days_30_360_us(start, end), 360)
    if dc is DayCount.THIRTY_E_360:
        return Fraction(days_30e_360(start, end), 360)
    if dc is DayCount.ACT_ACT_ISDA:
        if start.year == end.year:
            return Fraction((end - start).days, _days_in_year(start.year))
        first = Fraction((date(start.year + 1, 1, 1) - start).days, _days_in_year(start.year))
        last = Fraction((end - date(end.year, 1, 1)).days, _days_in_year(end.year))
        return first + (end.year - start.year - 1) + last
    if dc is DayCount.ACT_ACT_ICMA:
        if ref_start is None or ref_end is None or not freq:
            raise ValueError("ACT/ACT ICMA needs ref_start, ref_end and freq")
        return Fraction((end - start).days, freq * (ref_end - ref_start).days)
    raise ValueError(f"unknown day count {dc!r}")
