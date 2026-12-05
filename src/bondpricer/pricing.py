"""Yield <-> price maths and risk measures (per 100 face).

Convention used (documented because it's the part people argue about):

* Accrual periods are *unadjusted*; only payment dates move with the calendar.
* For yield-based pricing the time to each cash flow is measured in coupon
  periods:  w = (1 - alpha) * units  for the first flow, then + units per
  period (units == 1 for regular periods; stubs use the actual-day ratio).
  alpha is the fraction of the current period already accrued, taken from the
  bond's own day count.  With a regular period this reduces to the standard
  street formula (and matches Excel's PRICE - see tests).
* Payment-date adjustment is ignored in yield pricing (street convention) but
  respected when discounting off a curve.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from functools import lru_cache

from .daycount import year_fraction
from .errors import PricingError
from .solver import safe_newton
from .termsheet import TermSheet, cash_flows, period_ends
from bisect import bisect_right


@dataclass(frozen=True)
class SettlementView:
    """Everything about (bond, settle) that doesn't depend on the yield.
    Cached, because a desk reprices the same bond many times per day."""
    bond_id: str
    settle: date
    freq: int
    times: tuple[float, ...]       # in coupon-period units from settlement
    flows: tuple[float, ...]       # per 100 face
    pay_dates: tuple[date, ...]
    accrued: float                 # per 100 face
    alpha: float                   # fraction of current period accrued
    coupon_rate: float


@lru_cache(maxsize=1 << 16)
def settlement_view(ts: TermSheet, settle: date) -> SettlementView:
    if settle < ts.dated_date:
        raise PricingError(f"{ts.bond_id}: settlement {settle} is before the dated date")
    if settle >= ts.maturity:
        raise PricingError(f"{ts.bond_id}: settlement {settle} is on/after maturity")

    cfs = cash_flows(ts)
    i = bisect_right(period_ends(ts), settle)       # first period ending after settle
    p = cfs[i].period
    full = year_fraction(ts.day_count, p.start, p.end, p.ref_start, p.ref_end, ts.freq)
    part = year_fraction(ts.day_count, p.start, settle, p.ref_start, p.ref_end, ts.freq)
    alpha = part / full

    t = (1 - alpha) * p.units
    times = [float(t)]
    for cf in cfs[i + 1:]:
        t += cf.period.units
        times.append(float(t))

    return SettlementView(
        bond_id=ts.bond_id,
        settle=settle,
        freq=ts.freq,
        times=tuple(times),
        flows=tuple(float(cf.amount) for cf in cfs[i:]),
        pay_dates=tuple(cf.pay_date for cf in cfs[i:]),
        accrued=float(cfs[i].coupon * alpha),
        alpha=float(alpha),
        coupon_rate=float(ts.coupon_rate),
    )


@dataclass(frozen=True)
class PriceResult:
    clean: float
    dirty: float
    accrued: float
    yield_: float
    macaulay: float       # years
    modified: float       # years
    convexity: float      # years^2
    dv01: float           # price change per 100 face for +1bp, dirty basis


def _dirty_and_slope(view: SettlementView, y: float, comp: int) -> tuple[float, float]:
    base = 1.0 + y / comp
    if base <= 0.0:
        raise PricingError("yield too negative for this compounding")
    scale = comp / view.freq
    pv = 0.0
    slope = 0.0
    for t, cf in zip(view.times, view.flows):
        n = t * scale
        df = base ** -n
        pv += cf * df
        slope -= cf * n * df / (comp * base)
    return pv, slope


def price_from_yield(ts: TermSheet, settle: date, y: float, comp: int | None = None) -> PriceResult:
    if not math.isfinite(y):
        raise PricingError("yield must be finite")
    view = settlement_view(ts, settle)
    c = comp or ts.freq
    if c <= 0:
        raise PricingError("compounding frequency must be positive")
    base = 1.0 + y / c
    if base <= 0.0:
        raise PricingError("yield too negative for this compounding")

    scale = c / view.freq
    dirty = d_mac = d_cvx = 0.0
    for t, cf in zip(view.times, view.flows):
        n = t * scale
        pv = cf * base ** -n
        dirty += pv
        d_mac += pv * (n / c)
        d_cvx += pv * n * (n + 1.0)
    macaulay = d_mac / dirty
    modified = macaulay / base
    convexity = d_cvx / (dirty * base * base * c * c)
    return PriceResult(
        clean=dirty - view.accrued, dirty=dirty, accrued=view.accrued, yield_=y,
        macaulay=macaulay, modified=modified, convexity=convexity,
        dv01=modified * dirty * 1e-4,
    )


def yield_from_price(ts: TermSheet, settle: date, clean_price: float, comp: int | None = None) -> PriceResult:
    if not math.isfinite(clean_price) or clean_price <= 0:
        raise PricingError("clean price must be a positive finite number")
    view = settlement_view(ts, settle)
    c = comp or ts.freq
    target = clean_price + view.accrued

    def fn(y: float) -> tuple[float, float]:
        pv, slope = _dirty_and_slope(view, y, c)
        return pv - target, slope

    y = safe_newton(fn, lo=-0.5 * c, hi=10.0, x0=max(view.coupon_rate, 0.01))
    return price_from_yield(ts, settle, y, c)
