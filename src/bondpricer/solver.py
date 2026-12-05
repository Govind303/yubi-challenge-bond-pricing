"""One root finder, used for both yield and z-spread."""
from __future__ import annotations

from typing import Callable

from .errors import PricingError


def safe_newton(
    fn: Callable[[float], tuple[float, float]],
    lo: float,
    hi: float,
    x0: float,
    xtol: float = 1e-14,
    ftol: float = 1e-11,
    maxiter: int = 200,
) -> float:
    """Newton's method that never leaves a bracket.

    ``fn(x)`` returns ``(f, f')`` and must be *decreasing* with f(lo) > 0 > f(hi)
    (true for price-minus-target as a function of yield or spread). Whenever a
    Newton step would escape the bracket we bisect instead, so convergence is
    guaranteed even for ugly inputs.
    """
    f_lo, _ = fn(lo)
    f_hi, _ = fn(hi)
    if not (f_lo > 0 > f_hi):
        raise PricingError("target price is outside the range this solver can reach")

    a, b = lo, hi
    x = min(max(x0, lo), hi)
    for _ in range(maxiter):
        fx, dfx = fn(x)
        if abs(fx) <= ftol:
            return x
        if fx > 0:
            a = x
        else:
            b = x
        xn = x - fx / dfx if dfx != 0.0 else a - 1.0   # forces the bisection branch
        if not (a < xn < b):
            xn = 0.5 * (a + b)
        if abs(xn - x) <= xtol:
            return xn
        x = xn
    raise PricingError("solver did not converge")
