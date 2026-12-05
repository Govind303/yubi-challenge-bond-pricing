from datetime import date
from fractions import Fraction

import pytest

from bondpricer.daycount import DayCount, days_30_360_us, days_30e_360, year_fraction


def test_act_act_isda_spans_leap_year():
    # the classic ISDA example: 61/365 + 121/366
    yf = year_fraction(DayCount.ACT_ACT_ISDA, date(2003, 11, 1), date(2004, 5, 1))
    assert yf == Fraction(61, 365) + Fraction(121, 366)
    assert float(yf) == pytest.approx(0.497724, abs=1e-6)


def test_act_act_isda_multi_year():
    yf = year_fraction(DayCount.ACT_ACT_ISDA, date(2019, 7, 1), date(2022, 7, 1))
    assert yf == Fraction(184, 365) + 2 + Fraction(181, 365)


def test_icma_regular_period_is_exactly_one_over_freq():
    yf = year_fraction(DayCount.ACT_ACT_ICMA, date(2024, 1, 15), date(2024, 7, 15),
                       date(2024, 1, 15), date(2024, 7, 15), 2)
    assert yf == Fraction(1, 2)


def test_icma_requires_reference_period():
    with pytest.raises(ValueError):
        year_fraction(DayCount.ACT_ACT_ICMA, date(2024, 1, 1), date(2024, 2, 1))


@pytest.mark.parametrize("d1,d2,expected", [
    (date(2024, 1, 31), date(2024, 3, 31), 60),     # 31st -> 30th on both ends
    (date(2024, 2, 29), date(2024, 8, 31), 180),    # last day of Feb start counts as 30
    (date(2023, 2, 28), date(2023, 3, 31), 30),
    (date(2024, 1, 30), date(2024, 1, 31), 0),
])
def test_30_360_us_rules(d1, d2, expected):
    assert days_30_360_us(d1, d2) == expected


def test_30_360_us_both_feb_end():
    # both last day of Feb -> both become 30, so exactly 12 months
    assert days_30_360_us(date(2023, 2, 28), date(2024, 2, 29)) == 360


def test_30e_360():
    assert days_30e_360(date(2024, 1, 31), date(2024, 3, 31)) == 60
    assert days_30e_360(date(2024, 2, 29), date(2024, 3, 31)) == 31


def test_basic_act_conventions():
    assert year_fraction(DayCount.ACT_360, date(2024, 1, 1), date(2024, 7, 1)) == Fraction(182, 360)
    assert year_fraction(DayCount.ACT_365F, date(2024, 1, 1), date(2025, 1, 1)) == Fraction(366, 365)


def test_zero_length_and_reversed():
    for dc in (DayCount.ACT_360, DayCount.THIRTY_360_US):
        assert year_fraction(dc, date(2024, 5, 5), date(2024, 5, 5)) == 0
        with pytest.raises(ValueError):
            year_fraction(dc, date(2024, 5, 6), date(2024, 5, 5))
