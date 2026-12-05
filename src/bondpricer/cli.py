"""Command line entry point:  python -m bondpricer.cli run"""
from __future__ import annotations

import argparse
import csv
import json
import platform
import sys
import time
from datetime import date
from pathlib import Path

from .elasticity import estimate_demand_elasticity, lerner_quote, price_yield_elasticity
from .engine import PricingEngine
from .pricing import price_from_yield, yield_from_price


def _fmt(x, nd=6):
    if isinstance(x, float):
        return "-" if x != x else f"{x:.{nd}f}"
    return str(x)


def cmd_run(args: argparse.Namespace) -> int:
    data = Path(args.data)
    engine = PricingEngine.from_files(data / "bonds.json", data / "curve.json")
    reqs = json.loads((data / "requests.json").read_text())

    t0 = time.perf_counter()
    results = engine.price_batch(reqs, workers=args.workers)
    dt = time.perf_counter() - t0

    print(f"{'id':<5} {'bond':<22} {'mode':<6} {'clean':>11} {'accrued':>9} {'yield%':>8} {'modDur':>7} {'DV01':>8}  settlement")
    ok = bad = 0
    for r in results:
        if "error" in r:
            bad += 1
            print(f"{r['id']:<5} ERROR  {r['error']}")
            continue
        ok += 1
        print(f"{r['id']:<5} {r['bond_id']:<22} {r['mode']:<6} {_fmt(r['clean']):>11} {_fmt(r['accrued']):>9} "
              f"{_fmt(r.get('yield', float('nan')) * 100 if 'yield' in r else float('nan'), 4):>8} "
              f"{_fmt(r.get('modified', float('nan')), 3):>7} {_fmt(r.get('dv01', float('nan')), 5):>8}  {r['settlement_amount']}")
    print(f"\npriced {ok} requests ({bad} rejected on purpose) in {dt * 1000:.1f} ms")

    # self-audit: every yield-mode result must survive price -> yield -> price
    worst = 0.0
    for q, r in zip(reqs, results):
        if "error" in r or q["mode"] != "yield":
            continue
        ts = engine.bonds[q["bond_id"]]
        back = yield_from_price(ts, date.fromisoformat(q["settle"]), r["clean"], q.get("comp"))
        worst = max(worst, abs(back.yield_ - q["value"]))
    print(f"round-trip yield error (worst of yield-mode rows): {worst:.2e}")
    if worst > 1e-9:
        print("FAIL: round trip drifted", file=sys.stderr)
        return 1

    # elasticity demo on the sample order-flow
    with open(data / "demand_observations.csv") as fh:
        rows = list(csv.DictReader(fh))
    est = estimate_demand_elasticity([float(r["quote_price"]) for r in rows],
                                     [float(r["executed_size"]) for r in rows])
    print(f"\ndemand elasticity: {est.elasticity:.3f}  95% CI [{est.ci95[0]:.3f}, {est.ci95[1]:.3f}]  R2={est.r_squared:.3f}  n={est.n}")
    ts = engine.bonds["SAMPLE-UST-2034"]
    res = price_from_yield(ts, date(2026, 12, 8), 0.0425)
    quote, capped = lerner_quote(res.clean, est.elasticity, max_markup_bps=args.max_markup_bps)
    print(f"model clean {res.clean:.4f} -> quote {quote:.4f} ({'capped at ' + str(args.max_markup_bps) + 'bp' if capped else 'unconstrained optimum'})")
    print(f"price-yield elasticity of SAMPLE-UST-2034: {price_yield_elasticity(res.modified, res.yield_):.4f}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2, sort_keys=True))
    print(f"\nwrote {out}")
    return 0


def cmd_bench(args: argparse.Namespace) -> int:
    from benchmarks.bench import main as bench_main   # imported lazily - only needed here
    return bench_main(["--n", str(args.n), "--workers", str(args.workers)])


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="bondpricer")
    sub = p.add_subparsers(dest="cmd")
    r = sub.add_parser("run", help="price the sample data end to end")
    r.add_argument("--data", default="data")
    r.add_argument("--out", default="out/results.json")
    r.add_argument("--workers", type=int, default=1)
    r.add_argument("--max-markup-bps", type=float, default=50.0)
    r.set_defaults(fn=cmd_run)
    b = sub.add_parser("bench", help="throughput / latency benchmark")
    b.add_argument("--n", type=int, default=20000)
    b.add_argument("--workers", type=int, default=1)
    b.set_defaults(fn=cmd_bench)
    args = p.parse_args(argv)
    if not getattr(args, "fn", None):
        args = p.parse_args(["run"] + (argv or []))
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
