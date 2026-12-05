import math
import random

import pytest

from bondpricer import PricingError, estimate_demand_elasticity, lerner_quote, price_yield_elasticity


def synthetic(true_e, n=60, noise=0.02, seed=7):
    rng = random.Random(seed)
    prices = [rng.uniform(95, 105) for _ in range(n)]
    qty = [1e6 * (p / 100) ** true_e * math.exp(rng.gauss(0, noise)) for p in prices]
    return prices, qty


def test_recovers_known_elasticity_within_ci():
    p, q = synthetic(-30.0)
    est = estimate_demand_elasticity(p, q)
    assert est.ci95[0] <= -30.0 <= est.ci95[1]
    assert est.elasticity == pytest.approx(-30.0, rel=0.05)
    assert est.r_squared > 0.9


def test_exact_data_gives_exact_elasticity():
    prices = [90, 95, 100, 105, 110]
    qty = [1000 * (p / 100) ** -2.5 for p in prices]
    est = estimate_demand_elasticity(prices, qty)
    assert est.elasticity == pytest.approx(-2.5, abs=1e-12)
    assert est.std_err < 1e-9


@pytest.mark.parametrize("p,q", [([1, 2], [1, 2]), ([1, 1, 1], [1, 2, 3]), ([1, 2, -3], [1, 2, 3]),
                                 ([1, 2, 3], [1, 0, 3]), ([1, 2, 3], [1, 2])])
def test_bad_data_rejected(p, q):
    with pytest.raises(PricingError):
        estimate_demand_elasticity(p, q)


def test_lerner_formula_and_cap():
    # e = -3  ->  p* = c * 3/2 ; with a huge cap the unconstrained optimum is returned
    q, capped = lerner_quote(100.0, -3.0, max_markup_bps=1e6)
    assert q == pytest.approx(150.0) and not capped
    q, capped = lerner_quote(100.0, -3.0, max_markup_bps=50)
    assert q == pytest.approx(100.5) and capped
    q, capped = lerner_quote(100.0, -0.5, max_markup_bps=50)      # inelastic: no finite optimum
    assert capped and q == pytest.approx(100.5)
    with pytest.raises(PricingError):
        lerner_quote(0.0, -2.0)


def test_price_yield_elasticity_sign():
    assert price_yield_elasticity(7.0, 0.05) == pytest.approx(-0.35)
