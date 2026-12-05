from datetime import date, timedelta
from fractions import Fraction

import pytest
from hypothesis import given, settings, strategies as st

from bondpricer.calendars import BDC, Calendar
from bondpricer.errors import TermSheetError
from bondpricer.schedule import add_months, build_periods


def test_regular_semiannual():
    ps = build_periods(date(2020, 3, 15), date(2023, 3, 15), 2, False, "short")
    assert [p.end for p in ps] == [date(2020, 9, 15), date(2021, 3, 15), date(2021, 9, 15),
                                   date(2022, 3, 15), date(2022, 9, 15), date(2023, 3, 15)]
    assert all(p.units == 1 for p in ps)


def test_short_front_stub():
    ps = build_periods(date(2025, 2, 10), date(2030, 7, 31), 2, True, "short")
    assert ps[0].start == date(2025, 2, 10) and ps[0].end == date(2025, 7, 31)
    assert ps[0].ref_start == date(2025, 1, 31)       # notional period start
    assert 0 < ps[0].units < 1


def test_long_stub_merges_first_two():
    short = build_periods(date(2025, 2, 10), date(2030, 7, 31), 2, True, "short")
    long_ = build_periods(date(2025, 2, 10), date(2030, 7, 31), 2, True, "long")
    assert len(long_) == len(short) - 1
    assert long_[0].end == short[1].end and long_[0].long_stub
    assert long_[0].units == 1 + short[0].units


def test_eom_rule_and_feb():
    ps = build_periods(date(2024, 2, 29), date(2029, 2, 28), 12, True, "short")
    # month ends all the way through when maturity is a month end
    assert all((p.end + timedelta(days=1)).day == 1 for p in ps)


def test_no_eom_keeps_day_of_month_but_clamps():
    # maturity on the 31st without EOM: day clamped in short months, restored in long ones
    assert add_months(date(2025, 8, 31), -6, 31, False) == date(2025, 2, 28)
    assert add_months(date(2025, 8, 31), -12, 31, False) == date(2024, 8, 31)


def test_bad_inputs():
    with pytest.raises(TermSheetError):
        build_periods(date(2020, 1, 1), date(2025, 1, 1), 5, False, "short")
    with pytest.raises(TermSheetError):
        build_periods(date(2025, 1, 1), date(2025, 1, 1), 2, False, "short")


def test_business_day_conventions():
    cal = Calendar("T", frozenset({date(2024, 8, 30)}))       # Fri holiday; Sat 31st, Sun 1st
    d = date(2024, 8, 30)
    assert cal.adjust(d, BDC.NONE) == d
    assert cal.adjust(d, BDC.FOLLOWING) == date(2024, 9, 2)
    assert cal.adjust(d, BDC.MOD_FOLLOWING) == date(2024, 8, 29)   # following would cross the month
    assert cal.adjust(d, BDC.PRECEDING) == date(2024, 8, 29)
    assert cal.add_business_days(date(2024, 8, 29), 1) == date(2024, 9, 2)


@settings(max_examples=300, deadline=None)
@given(
    dated=st.dates(date(2005, 1, 1), date(2035, 12, 31)),
    span=st.integers(1, 12000),
    freq=st.sampled_from([1, 2, 3, 4, 6, 12]),
    eom=st.booleans(),
    stub=st.sampled_from(["short", "long"]),
)
def test_schedule_invariants(dated, span, freq, eom, stub):
    maturity = dated + timedelta(days=span)
    ps = build_periods(dated, maturity, freq, eom, stub)
    assert ps[0].start == dated and ps[-1].end == maturity
    for a, b in zip(ps, ps[1:]):
        assert a.end == b.start                    # contiguous, no gaps or overlaps
    assert all(p.start < p.end and p.units > 0 for p in ps)
    assert all(p.units == 1 for p in ps[1:])       # only the first period may be irregular
    assert ps[0].units <= 2
