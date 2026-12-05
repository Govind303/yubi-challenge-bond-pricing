"""Price elasticity of demand.

The problem statement just says "price elasticity of demand", so I read it two
ways and implement both:

1. Client-demand elasticity: from observed (quote price, executed size) pairs
   fit  ln Q = a + e * ln P  by OLS. ``e`` is the elasticity. A dealer then
   uses it for a Lerner-style markup, capped so we never quote something silly.
2. Price-yield elasticity: how many % the bond price moves per 1% move in yield,
   which for a bond is simply -modified_duration * yield.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

from .errors import PricingError

# two-sided 95% Student-t critical values, df 1..30
_T95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228,
        2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086,
        2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042)


def _t_crit(df: int) -> float:
    if df <= 30:
        return _T95[df - 1]
    if df <= 60:
        return 2.04      # slightly conservative
    return 2.0 if df <= 120 else 1.96


@dataclass(frozen=True)
class ElasticityEstimate:
    elasticity: float
    std_err: float
    ci95: tuple[float, float]
    r_squared: float
    n: int


def estimate_demand_elasticity(prices: Sequence[float], quantities: Sequence[float]) -> ElasticityEstimate:
    if len(prices) != len(quantities):
        raise PricingError("prices and quantities must have the same length")
    n = len(prices)
    if n < 3:
        raise PricingError("need at least 3 observations")
    if any(p <= 0 or not math.isfinite(p) for p in prices) or any(q <= 0 or not math.isfinite(q) for q in quantities):
        raise PricingError("prices and quantities must be positive and finite")

    x = [math.log(p) for p in prices]
    y = [math.log(q) for q in quantities]
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    if sxx < 1e-18:
        raise PricingError("no price variation - elasticity is not identifiable")
    sxy = sum((a - mx) * (b - my) for a, b in zip(x, y))
    slope = sxy / sxx
    intercept = my - slope * mx
    sse = sum((b - (intercept + slope * a)) ** 2 for a, b in zip(x, y))
    sst = sum((b - my) ** 2 for b in y)
    se = math.sqrt(sse / (n - 2) / sxx)
    half = _t_crit(n - 2) * se
    r2 = 1.0 - sse / sst if sst > 0 else 1.0
    return ElasticityEstimate(slope, se, (slope - half, slope + half), r2, n)


def lerner_quote(cost_price: float, elasticity: float, max_markup_bps: float = 50.0) -> tuple[float, bool]:
    """Profit-maximising price p* = c * e / (1 + e) for e < -1, capped.

    Returns (quote, capped). With |e| <= 1 demand is inelastic and there is no
    finite optimum, so we just return the cap.
    """
    if cost_price <= 0:
        raise PricingError("cost price must be positive")
    cap = cost_price * (1 + max_markup_bps / 1e4)
    if elasticity >= -1.0:
        return cap, True
    p_star = cost_price * elasticity / (1.0 + elasticity)
    return (cap, True) if p_star > cap else (p_star, False)


def price_yield_elasticity(modified_duration: float, y: float) -> float:
    return -modified_duration * y
