"""Throughput / latency / accuracy benchmark on a seeded random universe.

Nothing here is tuned to the sample data: bonds, settle dates and yields are all
drawn from a fixed-seed RNG, so the numbers are reproducible on the same box
(timings obviously vary a little between machines).
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import random
import statistics
import sys
import time
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

from bondpricer import DayCount, PricingEngine, ZeroCurve
from bondpricer.calendars import BDC
from bondpricer.pricing import settlement_view
from bondpricer.termsheet import TermSheet, cash_flows, period_ends

SEED = 20261204


def universe(rng: random.Random, n_bonds: int) -> dict[str, TermSheet]:
    dcs = [d for d in DayCount]
    bonds = {}
    for i in range(n_bonds):
        dated = date(2020, 1, 1) + timedelta(days=rng.randint(0, 2200))
        maturity = dated + timedelta(days=rng.randint(400, 365 * 30))
        dc = rng.choice(dcs)
        stub = "short" if dc is DayCount.ACT_ACT_ICMA else rng.choice(["short", "long"])
        bid = f"B{i:05d}"
        bonds[bid] = TermSheet(bid, Fraction(rng.randint(0, 1400), 10000), maturity, dated,
                               rng.choice([1, 2, 4, 12]), dc, rng.choice(list(BDC)),
                               eom=rng.random() < 0.3, stub=stub)
    return bonds


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


def timed(engine: PricingEngine, reqs: list[dict]) -> tuple[list[dict], list[float]]:
    out, lat = [], []
    for r in reqs:
        t = time.perf_counter_ns()
        out.append(engine.safe_price(r))
        lat.append((time.perf_counter_ns() - t) / 1e3)      # microseconds
    return out, lat


def summarise(name: str, lat: list[float], wall: float) -> dict:
    row = {"phase": name, "n": len(lat), "req_per_s": len(lat) / wall,
           "p50_us": pct(lat, 0.50), "p95_us": pct(lat, 0.95), "p99_us": pct(lat, 0.99), "max_us": max(lat)}
    print(f"{name:<28} n={row['n']:>6}  {row['req_per_s']:>9,.0f} req/s   "
          f"p50 {row['p50_us']:>7.1f}us  p95 {row['p95_us']:>7.1f}us  p99 {row['p99_us']:>8.1f}us  max {row['max_us']:>9.1f}us")
    return row


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=20000)
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--out", default="out/bench.json")
    args = ap.parse_args(argv)

    rng = random.Random(SEED)
    bonds = universe(rng, 2000)
    curve = ZeroCurve.from_pillars(date(2026, 12, 4), [(0.5, 0.06), (2, 0.065), (5, 0.07), (10, 0.072), (30, 0.074)])
    engine = PricingEngine(bonds, curve)
    ids = list(bonds)

    # build requests: unique (bond, settle) pairs so the cold path is really cold
    yield_reqs = []
    for k in range(args.n):
        ts = bonds[rng.choice(ids)]
        span = (ts.maturity - ts.dated_date).days
        settle = ts.dated_date + timedelta(days=rng.randint(0, span - 1))
        yield_reqs.append({"id": k, "bond_id": ts.bond_id, "settle": settle.isoformat(),
                           "mode": "yield", "value": rng.uniform(0.005, 0.20)})

    rows = []
    clear = lambda: [f.cache_clear() for f in (settlement_view, cash_flows, period_ends)]

    clear()
    t0 = time.perf_counter()
    priced, lat = timed(engine, yield_reqs)
    rows.append(summarise("yield->price (cold)", lat, time.perf_counter() - t0))
    assert not any("error" in p for p in priced), [p for p in priced if "error" in p][:3]

    price_reqs = [{"id": r["id"], "bond_id": r["bond_id"], "settle": r["settle"], "mode": "price",
                   "value": p["clean"]} for r, p in zip(yield_reqs, priced) if p["clean"] > 1e-6]
    no_curve = PricingEngine(bonds)               # isolate the yield solver from z-spread work
    clear()
    t0 = time.perf_counter()
    solved, lat = timed(no_curve, price_reqs)
    rows.append(summarise("price->yield (cold)", lat, time.perf_counter() - t0))

    t0 = time.perf_counter()
    _, lat = timed(no_curve, price_reqs)
    rows.append(summarise("price->yield (warm cache)", lat, time.perf_counter() - t0))

    # curve work only makes sense on/after the curve date, so draw settles from there
    val = curve.valuation_date
    live = [b for b in bonds.values() if b.maturity > val + timedelta(days=30)]
    curve_reqs = []
    for k in range(args.n):
        ts = rng.choice(live)
        lo = max(ts.dated_date, val)
        settle = lo + timedelta(days=rng.randint(0, (ts.maturity - lo).days - 1))
        curve_reqs.append({"id": k, "bond_id": ts.bond_id, "settle": settle.isoformat(),
                           "mode": "curve", "value": rng.uniform(-50, 500)})
    clear()
    t0 = time.perf_counter()
    curve_out, lat = timed(engine, curve_reqs)
    rows.append(summarise("curve pricing (cold)", lat, time.perf_counter() - t0))
    assert not any("error" in c for c in curve_out)

    zs_reqs = [{"id": r["id"], "bond_id": r["bond_id"], "settle": r["settle"], "mode": "price", "value": c["clean"]}
               for r, c in zip(curve_reqs, curve_out) if c["clean"] > 1e-6]
    zs_reqs = zs_reqs[: args.n // 4]
    t0 = time.perf_counter()
    zs_out, lat = timed(engine, zs_reqs)
    rows.append(summarise("price->yield+z-spread (warm)", lat, time.perf_counter() - t0))
    zs_err = max(abs(z["z_spread_bps"] - r["value"]) for z, r in zip(zs_out, curve_reqs) if "error" not in z)

    if args.workers > 1:
        t0 = time.perf_counter()
        engine.price_batch(yield_reqs, workers=args.workers)
        wall = time.perf_counter() - t0
        rows.append({"phase": f"batch x{args.workers} workers", "n": len(yield_reqs), "req_per_s": len(yield_reqs) / wall})
        print(f"batch with {args.workers} workers: {len(yield_reqs) / wall:,.0f} req/s")

    # accuracy: price->yield must give back the yield we started from (and z-spread the spread)
    by_id = {r["id"]: r["value"] for r in yield_reqs}
    errs = [abs(s["yield"] - by_id[s["id"]]) for s in solved if "error" not in s]
    failures = sum(1 for s in solved + zs_out if "error" in s)
    print(f"\nround-trip |dy|: max {max(errs):.2e}  mean {statistics.fmean(errs):.2e}  (n={len(errs)}, solver failures={failures})")
    print(f"z-spread round-trip max error: {zs_err:.2e} bp (n={len(zs_out)})")

    env = {"python": platform.python_version(), "machine": platform.machine(), "cpus": os.cpu_count(),
           "os": platform.platform(), "seed": SEED, "bonds": len(bonds), "requests": args.n}
    print("env:", env)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps({"env": env, "rows": rows, "max_roundtrip_dy": max(errs), "max_zspread_err_bp": zs_err,
                                          "solver_failures": failures}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
