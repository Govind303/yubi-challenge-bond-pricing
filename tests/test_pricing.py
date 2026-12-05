from datetime import date, timedelta
from fractions import Fraction

import pytest
from hypothesis import assume, given, settings, strategies as st

from bondpricer import (DayCount, PricingError, price_from_yield, yield_from_price)
from bondpricer.calendars import BDC
from bondpricer.pricing import settlement_view
from bondpricer.termsheet import TermSheet, cash_flows

from . import reference_decimal as ref
from .helpers import make_bond


def test_matches_excel_price_documentation_example():
    # Excel PRICE(2008-02-15, 2017-11-15, 5.75%, 6.5%, 100, 2, basis 0) = 94.63436162
    ts = make_bond("5.75", date(2017, 11, 15), date(2007, 11, 15))
    r = price_from_yield(ts, date(2008, 2, 15), 0.065)
    assert r.clean == pytest.approx(94.63436162, abs=5e-9)
    assert r.accrued == pytest.approx(1.4375, abs=1e-12)


def test_parity_with_decimal_reference_semiannual():
    ts = make_bond("5.75", date(2017, 11, 15), date(2007, 11, 15))
    flows = [2.875] * 19 + [102.875]
    exps = [0.5 + i for i in range(20)]
    for y in (0.0, 0.01, 0.065, 0.12, 0.35):
        got = price_from_yield(ts, date(2008, 2, 15), y)
        p, mac, mod, cvx = ref.risk(flows, exps, y, 2)
        assert got.dirty == pytest.approx(float(p), rel=1e-13)
        assert got.macaulay == pytest.approx(float(mac), rel=1e-12)
        assert got.modified == pytest.approx(float(mod), rel=1e-12)
        assert got.convexity == pytest.approx(float(cvx), rel=1e-12)


def test_parity_with_decimal_reference_act_act_annual():
    # hand-derived: dated 2020-03-15, 5% annual ACT/ACT ICMA, settle 2022-09-15
    # alpha = 184/365 (days since 2022-03-15 over a 365-day reference period)
    ts = make_bond("5", date(2025, 3, 15), date(2020, 3, 15), freq=1, dc=DayCount.ACT_ACT_ICMA)
    alpha = Fraction(184, 365)
    exps = [float(1 - alpha), float(2 - alpha), float(3 - alpha)]
    flows = [5, 5, 105]
    for y in (0.02, 0.05, 0.09):
        got = price_from_yield(ts, date(2022, 9, 15), y)
        assert got.dirty == pytest.approx(float(ref.dirty_price(flows, exps, y, 1)), rel=1e-13)
        assert got.accrued == pytest.approx(5 * 184 / 365, rel=1e-13)


def test_par_bond_on_coupon_date():
    ts = make_bond("6", date(2030, 6, 15), date(2020, 6, 15))
    r = price_from_yield(ts, date(2025, 6, 15), 0.06)
    assert r.clean == pytest.approx(100.0, abs=1e-10)
    assert r.accrued == 0.0


def test_zero_coupon_duration_equals_time_to_maturity():
    ts = make_bond("0", date(2030, 6, 15), date(2020, 6, 15), freq=1, dc=DayCount.ACT_ACT_ICMA)
    r = price_from_yield(ts, date(2025, 6, 15), 0.05)
    assert r.macaulay == pytest.approx(5.0, abs=1e-9)
    assert r.clean == pytest.approx(100 / 1.05 ** 5, rel=1e-12)


def test_settlement_on_coupon_date_pays_seller_the_coupon():
    ts = make_bond("5", date(2030, 6, 15), date(2020, 6, 15))
    view = settlement_view(ts, date(2025, 6, 15))
    assert view.accrued == 0.0 and len(view.flows) == 10        # the 2025-06-15 coupon is gone
    day_before = settlement_view(ts, date(2025, 6, 14))
    assert len(day_before.flows) == 11 and day_before.accrued == pytest.approx(2.5 * 179 / 180)


def test_duration_and_convexity_match_finite_differences():
    ts = make_bond("7.1", date(2034, 4, 8), date(2024, 4, 8))
    s, y, h = date(2026, 12, 8), 0.0715, 1e-5
    mid, up, dn = (price_from_yield(ts, s, v).dirty for v in (y, y + h, y - h))
    r = price_from_yield(ts, s, y)
    assert r.modified == pytest.approx(-(up - dn) / (2 * h) / mid, rel=1e-7)
    assert r.convexity == pytest.approx((up + dn - 2 * mid) / (h * h) / mid, rel=1e-5)
    assert r.dv01 == pytest.approx(-(up - dn) / (2 * h) * 1e-4, rel=1e-7)


def test_price_strictly_decreasing_in_yield():
    ts = make_bond("4.5", date(2031, 1, 22), date(2021, 1, 22), dc=DayCount.ACT_365F)
    ps = [price_from_yield(ts, date(2026, 3, 3), y / 1000).clean for y in range(-20, 400, 5)]
    assert all(a > b for a, b in zip(ps, ps[1:]))


def test_other_compounding():
    ts = make_bond("6", date(2030, 6, 15), date(2020, 6, 15))
    a = price_from_yield(ts, date(2025, 6, 15), 0.06, comp=2).clean
    b = price_from_yield(ts, date(2025, 6, 15), 0.06, comp=1).clean
    # 6% compounded annually is a *lower* effective yield than 6% semiannual, so the price is higher
    assert a == pytest.approx(100.0, abs=1e-10) and b > a


# ---------- error handling: bad input must raise, never return garbage ----------

def test_rejects_bad_inputs():
    ts = make_bond()
    with pytest.raises(PricingError):
        price_from_yield(ts, date(2030, 6, 15), 0.05)          # at maturity
    with pytest.raises(PricingError):
        price_from_yield(ts, date(2019, 1, 1), 0.05)           # before dated date
    for bad in (float("nan"), float("inf"), -5.0):
        with pytest.raises(PricingError):
            price_from_yield(ts, date(2025, 1, 1), bad)
    for bad in (0.0, -1.0, float("nan")):
        with pytest.raises(PricingError):
            yield_from_price(ts, date(2025, 1, 1), bad)


def test_unreachable_price_raises():
    ts = make_bond("5")
    with pytest.raises(PricingError):
        yield_from_price(ts, date(2025, 1, 1), 1e-9)           # would need an absurd yield


# ---------- property tests over random term sheets ----------

@st.composite
def bonds_and_settles(draw):
    dated = draw(st.dates(date(2012, 1, 1), date(2030, 12, 31)))
    maturity = dated + timedelta(days=draw(st.integers(200, 11000)))
    freq = draw(st.sampled_from([1, 2, 4, 12]))
    dc = draw(st.sampled_from(list(DayCount)))
    stub = draw(st.sampled_from(["short", "long"]))
    assume(not (stub == "long" and dc is DayCount.ACT_ACT_ICMA))
    ts = TermSheet("H", Fraction(draw(st.integers(0, 1500)), 10000), maturity, dated, freq, dc,
                   BDC.FOLLOWING, eom=draw(st.booleans()), stub=stub)
    span = (maturity - dated).days
    settle = dated + timedelta(days=draw(st.integers(0, span - 1)))
    return ts, settle


@settings(max_examples=400, deadline=None)
@given(bonds_and_settles(), st.floats(0.001, 0.30))
def test_yield_price_round_trip(case, y):
    ts, settle = case
    clean = price_from_yield(ts, settle, y).clean
    assume(clean > 1e-6)
    back = yield_from_price(ts, settle, clean).yield_
    assert back == pytest.approx(y, abs=1e-9)


@settings(max_examples=300, deadline=None)
@given(bonds_and_settles(), st.floats(0.001, 0.30))
def test_accrued_bounds_and_positive_risk(case, y):
    ts, settle = case
    r = price_from_yield(ts, settle, y)
    cfs = cash_flows(ts)
    cur = next(cf for cf in cfs if cf.period.end > settle)
    assert 0 <= r.accrued <= float(cur.coupon) + 1e-12
    assert r.dirty > 0 and r.macaulay > 0 and r.convexity > 0
    assert r.modified < r.macaulay
    # A bond can't have a longer duration than its remaining life. Yield-based time is counted in
    # *nominal* coupon periods (a month is always 1/12 year), so for monthly coupons it can exceed
    # calendar time by ~9% (28-day vs 30.4-day month); 30/360 end-of-Feb rules add up to a few days
    # more near the end of a period. 12% + 0.02y of slack leaves headroom without hiding real bugs.
    assert r.macaulay <= (ts.maturity - settle).days / 365.0 * 1.12 + 0.02
