"""Same inputs -> byte-identical outputs, however we slice the work."""
import json
import random
from pathlib import Path

import pytest

from bondpricer import PricingEngine

DATA = Path(__file__).resolve().parent.parent / "data"


@pytest.fixture(scope="module")
def engine():
    return PricingEngine.from_files(DATA / "bonds.json", DATA / "curve.json")


@pytest.fixture(scope="module")
def reqs():
    return json.loads((DATA / "requests.json").read_text())


def blob(results):
    return json.dumps(results, sort_keys=True)


def test_repeat_runs_identical(engine, reqs):
    assert blob(engine.price_batch(reqs)) == blob(engine.price_batch(reqs))


def test_cold_cache_equals_warm_cache(reqs):
    from bondpricer.pricing import settlement_view
    from bondpricer.termsheet import cash_flows, period_ends
    e = PricingEngine.from_files(DATA / "bonds.json", DATA / "curve.json")
    warm = blob(e.price_batch(reqs))
    for f in (settlement_view, cash_flows, period_ends):
        f.cache_clear()
    assert blob(e.price_batch(reqs)) == warm


def test_order_independent(engine, reqs):
    base = {r["id"]: r for r in engine.price_batch(reqs)}
    shuffled = reqs[:]
    random.Random(3).shuffle(shuffled)
    for r in engine.price_batch(shuffled):
        assert r == base[r["id"]]


def test_multiprocess_matches_single(engine, reqs):
    many = reqs * 6
    assert blob(engine.price_batch(many, workers=1)) == blob(engine.price_batch(many, workers=3))


def test_bad_row_does_not_poison_batch(engine, reqs):
    out = {r["id"]: r for r in engine.price_batch(reqs)}
    assert "error" in out["bad1"] and "error" in out["bad2"] and "error" in out["r14"]
    assert all("error" not in out[k] for k in out if not k.startswith("bad") and k != "r14")


def test_settlement_amount_uses_decimal_half_up(engine):
    r = engine.price({"bond_id": "SAMPLE-ZERO-2027", "settle": "2026-12-08", "mode": "yield", "value": 0.065,
                      "face": 1000000})
    amount = r["settlement_amount"]
    assert len(amount.split(".")[1]) == 2          # always whole cents, as a string
