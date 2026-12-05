"""Zero curve (market data) and curve-based pricing / z-spread."""
from __future__ import annotations

import math
from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from typing import Sequence

from .errors import PricingError
from .pricing import settlement_view
from .solver import safe_newton
from .termsheet import TermSheet


@dataclass(frozen=True)
class ZeroCurve:
    """Continuously-compounded zero rates, linear in rate between pillars,
    flat beyond the ends. Time is ACT/365F from the valuation date."""
    valuation_date: date
    tenors: tuple[float, ...]      # years, strictly increasing
    rates: tuple[float, ...]

    @classmethod
    def from_pillars(cls, valuation_date: date, pillars: Sequence[tuple[float, float]]) -> "ZeroCurve":
        pts = sorted(pillars)
        if not pts:
            raise PricingError("curve needs at least one pillar")
        ts = [p[0] for p in pts]
        if any(b <= a for a, b in zip(ts, ts[1:])) or ts[0] <= 0:
            raise PricingError("curve tenors must be positive and strictly increasing")
        return cls(valuation_date, tuple(ts), tuple(p[1] for p in pts))

    def t(self, d: date) -> float:
        return (d - self.valuation_date).days / 365.0

    def zero(self, t: float) -> float:
        ts, rs = self.tenors, self.rates
        if t <= ts[0]:
            return rs[0]
        if t >= ts[-1]:
            return rs[-1]
        i = bisect_right(ts, t)
        w = (t - ts[i - 1]) / (ts[i] - ts[i - 1])
        return rs[i - 1] + w * (rs[i] - rs[i - 1])

    def df(self, d: date) -> float:
        t = self.t(d)
        return math.exp(-self.zero(max(t, 0.0)) * max(t, 0.0))


def _dirty_curve(ts: TermSheet, settle: date, curve: ZeroCurve, z: float) -> tuple[float, float]:
    if settle < curve.valuation_date:
        # discounting "backwards" through a curve that doesn't exist yet gives nonsense,
        # and the z-spread would silently have no effect on the price
        raise PricingError(f"settlement {settle} is before the curve valuation date {curve.valuation_date}")
    view = settlement_view(ts, settle)
    t0 = max(curve.t(settle), 0.0)
    df0 = curve.df(settle)
    pv = slope = 0.0
    for d, cf in zip(view.pay_dates, view.flows):
        dt = max(curve.t(d), t0) - t0
        leg = cf * curve.df(d) / df0 * math.exp(-z * dt)
        pv += leg
        slope -= leg * dt
    return pv, slope


def price_from_curve(ts: TermSheet, settle: date, curve: ZeroCurve, z_spread: float = 0.0) -> tuple[float, float]:
    """Returns (clean, dirty) per 100 face."""
    dirty, _ = _dirty_curve(ts, settle, curve, z_spread)
    return dirty - settlement_view(ts, settle).accrued, dirty


def z_spread_from_price(ts: TermSheet, settle: date, curve: ZeroCurve, clean_price: float) -> float:
    if not math.isfinite(clean_price) or clean_price <= 0:
        raise PricingError("clean price must be a positive finite number")
    target = clean_price + settlement_view(ts, settle).accrued

    def fn(z: float) -> tuple[float, float]:
        pv, slope = _dirty_curve(ts, settle, curve, z)
        return pv - target, slope

    return safe_newton(fn, lo=-0.5, hi=5.0, x0=0.0)
