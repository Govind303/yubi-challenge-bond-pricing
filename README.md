# yubi-challenge-bond-pricing

**Problem 1 - High-Precision Bond Pricing Engine** (Yubi Engineering Campus Challenge)

A deterministic bond pricer written in plain Python 3.12 - no third-party runtime
dependencies. It reads term sheets and market data, builds exact coupon schedules,
and converts between yield and price with duration / convexity / DV01, curve-based
pricing with z-spread, and a small price-elasticity module.

## Run it (one command)

```bash
make run            # ~6 s on a 1-vCPU box; stdlib only, nothing to install
# or
docker build -t bondpricer . && docker run --rm bondpricer
```

`make run` prices `data/requests.json` (16 requests, 3 are *meant* to be rejected),
self-checks that price -> yield round-trips, fits an elasticity on
`data/demand_observations.csv`, writes `out/results.json`, then runs a 5,000-request
benchmark.

Tests: `pip install -r requirements.lock && make test` (64 tests, ~2 s).
Full benchmark: `make bench`.

> Note: I was able to run `make run` and the tests locally, but the Docker build
> itself wasn't exercised on the machine I developed on - please build once before relying on it.

## How a request flows

```
requests.json --> PricingEngine.price()
                    |-- TermSheet (exact Fractions, validated)
                    |-- cash_flows()        schedule.py + daycount.py + calendars.py   [cached]
                    |-- settlement_view()   accrued, time-to-each-flow, flows           [cached]
                    |-- mode "yield"  -> price_from_yield()     (float loop, analytic risk)
                    |-- mode "price"  -> yield_from_price()     (safe Newton, bracketed)
                    |                    + z-spread if a curve is loaded
                    `-- mode "curve"  -> price_from_curve()     (zero curve + z-spread)
                  --> dict result (+ Decimal settlement amount)   bad rows -> {"error": ...}
```

## Layout

```
src/bondpricer/
  daycount.py    ACT/360, ACT/365F, 30/360US, 30E/360, ACT/ACT ISDA & ICMA (exact Fractions)
  calendars.py   weekends + supplied holidays; none/following/mod-following/preceding
  schedule.py    backward schedule from maturity, EOM rule, short/long front stubs
  termsheet.py   frozen TermSheet + exact cash flows
  pricing.py     yield<->price, Macaulay/modified duration, convexity, DV01
  solver.py      bracketed Newton (falls back to bisection, never escapes the bracket)
  curve.py       zero curve, curve pricing, z-spread
  elasticity.py  demand elasticity (log-log OLS + CI), Lerner quote, price-yield elasticity
  engine.py      request API, batch + process pool, per-row error isolation
  cli.py         `run` and `bench`
tests/           unit, edge-case, property (Hypothesis) and invariant tests
benchmarks/      seeded random-universe benchmark
data/            sample bonds (made-up IDs), curve, requests, demand observations
```

## Request format

```json
{"id": "r1", "bond_id": "SAMPLE-UST-2034", "settle": "2026-12-08",
 "mode": "yield" | "price" | "curve", "value": 0.0425, "face": 1000000, "comp": 2}
```

`value` is a yield (decimal), a clean price per 100, or a z-spread in bp, depending on `mode`.
`comp` (optional) overrides the compounding frequency; it defaults to the coupon frequency.

## Conventions worth knowing

* Accrual periods are **unadjusted**; only payment dates follow the business-day rule.
* Yield pricing counts time in coupon periods (street convention); it matches Excel's
  `PRICE` (tested: 94.63436162). Payment-date adjustment only matters for curve pricing.
* Coupons are `rate x year_fraction(period)`, so ACT/360 and ACT/365F coupons vary with the number of days.
* Settling on a coupon date means the buyer does **not** get that coupon.
* Money for settlement amounts uses `Decimal`, rounded half-up to cents.
* "Price elasticity of demand" is ambiguous in the brief; I implemented both
  a client-demand elasticity (RFQ price vs. size) and the price-yield elasticity. The sample
  demand data gives a large |e| (~44) because bond prices barely move in log terms;
  the Lerner markup is therefore capped (default 50bp).

## Not supported (on purpose, for now)

Floating-rate / inflation-linked / amortising / callable bonds, ex-dividend periods,
long stubs under ACT/ACT ICMA (rejected with a clear error), and real holiday calendars
(you pass the holidays in).
