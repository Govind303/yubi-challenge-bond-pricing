import math
from datetime import date

import pytest

from bondpricer import PricingError, ZeroCurve, price_from_curve, z_spread_from_price
from bondpricer.pricing import settlement_view
from .helpers import make_bond

VAL = date(2025, 1, 15)


def flat(r):
    return ZeroCurve.from_pillars(VAL, [(1, r), (10, r)])


def test_flat_curve_matches_hand_discounting():
    ts = make_bond("5", date(2028, 1, 15), date(2023, 1, 15))
    view = settlement_view(ts, VAL)
    manual = sum(cf * math.exp(-0.04 * (d - VAL).days / 365) for d, cf in zip(view.pay_dates, view.flows))
    clean, dirty = price_from_curve(ts, VAL, flat(0.04))
    assert dirty == pytest.approx(manual, rel=1e-13)
    assert clean == pytest.approx(dirty - view.accrued)


def test_z_spread_round_trip_and_sign():
    ts = make_bond("6", date(2032, 1, 15), date(2022, 1, 15))
    curve = ZeroCurve.from_pillars(VAL, [(0.5, 0.03), (2, 0.035), (5, 0.04), (10, 0.045)])
    for z_bp in (-50, 0, 25, 180, 600):
        clean, _ = price_from_curve(ts, VAL, curve, z_bp / 1e4)
        assert z_spread_from_price(ts, VAL, curve, clean) * 1e4 == pytest.approx(z_bp, abs=1e-6)
    lo, hi = (price_from_curve(ts, VAL, curve, z)[0] for z in (0.0, 0.01))
    assert hi < lo                      # wider spread, lower price


def test_df_monotone_and_flat_extrapolation():
    c = ZeroCurve.from_pillars(VAL, [(1, 0.03), (5, 0.05)])
    dfs = [c.df(date(2025 + k, 1, 15)) for k in range(0, 12)]
    assert all(a > b for a, b in zip(dfs, dfs[1:]))
    assert c.zero(0.1) == 0.03 and c.zero(50) == 0.05
    assert c.df(VAL) == 1.0


def test_bad_curves_rejected():
    with pytest.raises(PricingError):
        ZeroCurve.from_pillars(VAL, [])
    with pytest.raises(PricingError):
        ZeroCurve.from_pillars(VAL, [(1, 0.03), (1, 0.04)])
    with pytest.raises(PricingError):
        ZeroCurve.from_pillars(VAL, [(0, 0.03)])


def test_settlement_before_curve_date_is_an_error():
    ts = make_bond("5", date(2028, 1, 15), date(2023, 1, 15))
    c = flat(0.04)
    with pytest.raises(PricingError):
        price_from_curve(ts, date(2024, 6, 1), c)
    with pytest.raises(PricingError):
        z_spread_from_price(ts, date(2024, 6, 1), c, 99.0)
