# Problem 1 – High-Precision Bond Pricing Engine

**Candidate Name:** Govindaraj A
**Institution & Roll Identifier:** College of Engineering Guindy, Anna University | 2023103522
**GitHub Repository Link:** https://github.com/Govind303/yubi-challenge-bond-pricing
**Target Commit Hash:** b6d9a7f1ebf785cd9c7fd31076a1b79f6b7ae4f9

## 1. Problem Definition
Build a deterministic, high-throughput pricer turning term sheets and market data (quoted yield, quoted price or zero curve) into prices, accrued interest and risk, honouring day counts, coupon schedules and demand elasticity. Deterministic; bad input fails loudly.

## 2. Solution Approach with Use Case
**Use case:** a desk gets an RFQ on a 7.10% semiannual G-Sec: price at 7.15%? yield at 94.50?
1. Load bond term sheets, curve and requests (JSON).
2. Build the exact coupon schedule (backward from maturity, EOM, stubs, holiday-adjusted pay dates).
3. Price from yield, or solve yield from price, or discount off the curve (with z-spread).
4. Return clean/dirty/accrued, durations, convexity, DV01 and a Decimal settlement amount.
5. Optionally fit elasticity from past RFQs and derive a capped quote.

**Trade-offs:** floats in the hot loop, exact `Fraction`s for dates/coupons; stdlib-only runtime (no dependency risk, slower than NumPy); bad rows return errors instead of aborting a batch.

## 3. User Interface Design
CLI plus JSON in/out (`make run`): results table, rejected rows with reasons, self-check lines. No GUI; the consumer is a pricing service.

## 4. System Architecture & Technical Approach
**Formulation.** Dirty price P(y)=Σ CFᵢ·(1+y/m)^(−nᵢ), nᵢ=(1−α)·u₁+Σ uⱼ, where α is the accrued fraction of the current period (bond's own day count) and u is period length in regular-period units (1, or actual-day ratio for stubs). Clean = P − accrued. Risk measures are analytic. Curve price: Σ CF·DF(t)·e^(−z·t), linear zero-rate interpolation. Demand: ln Q = a + ε ln P (OLS, 95% CI); capped Lerner quote p* = c·ε/(1+ε).
**Choices.** `Fraction` day counts (no rounding drift); `lru_cache` on schedules and (bond, settle) views, since yield-independent work dominates repeat pricing; bracketed Newton with bisection fallback (fast, guaranteed convergence); frozen dataclasses, so workers share nothing.

## 5. Invariants, Concurrency & Edge Conditions
**Invariants (64 tests, incl. Hypothesis property tests):**
- Bit-identical output across repeats, cold vs warm cache, shuffled order, 1 vs 3 worker processes.
- Round trip |Δy| ≤ 1e-9 on random bonds; par bond at coupon yield on a coupon date prices at 100.
- Price strictly decreasing in yield; 0 ≤ accrued ≤ coupon; schedules contiguous, ending at maturity.
- Parity: Excel `PRICE` example (94.63436162) and an independent 60-digit Decimal reference (price 1e-13, risk 1e-12); analytic risk matches finite differences.
- NaN/inf, non-positive price, settlement ≥ maturity or before curve date, unreachable prices → typed errors.

**Edge cases tested:** settle on/before a coupon date, leap day, end-of-Feb 30/360, EOM schedules, short/long stubs, zero coupon, monthly 30-year bonds, mod-following across month-end, 35% yields, duplicate IDs, malformed term sheets, a bad row inside a batch.

## 6. Empirical Benchmarks & Performance Metrics
Environment: Python 3.12.3, 1-vCPU Linux container, single process, seed 20261204, 2,000 random bonds (all conventions, 1–30y), 20,000 requests, unique (bond, settle) pairs.

- yield→price (cold): 7,591 req/s, p50 51 µs, p99 1.36 ms
- price→yield (cold): 5,699 req/s, p50 73 µs, p99 1.44 ms
- price→yield (warm cache): 20,663 req/s, p50 28 µs, p99 0.27 ms
- curve pricing (cold): 6,492 req/s, p50 62 µs, p99 1.39 ms

Accuracy: max |Δy| 3.4e-12 (20,000 solves, 0 failures); z-spread round trip ≤ 3.2e-8 bp. Multi-core scaling was **not** measured (1 vCPU); only output equality across workers is tested. Timings are indicative; rerun `make bench` on target hardware.

## 7. Trade-Off Analysis & Scalability Limits
- Float64 vs Decimal: ~1e-13 relative error accepted; money is Decimal-rounded.
- Memory vs speed: caches (65k views) grow with distinct (bond, settle) pairs.
- Unadjusted accrual and nominal-period time follow street convention.

**At 10× load:** the pure-Python per-flow loop (up to 360 flows for monthly 30-year bonds) is the CPU bottleneck, and cache memory is next. Remediation: shard by `bond_id` across processes (already stateless), batch same-bond requests into a vectorised NumPy/Rust kernel, add curve discount-factor tables.

## 8. AI Assistance Audit Log
**Tools:** Claude (Anthropic, chat) drafted the code, tests and documents; I reviewed, ran and own the result.
**Flaws found and fixed (also two backwards test assertions, caught in review):**
1. *Wrong invariant.* Claude asserted Macaulay duration ≤ 1.02 × calendar time to maturity. Hypothesis falsified it (monthly bond: 0.2097y vs 75 days; Feb-end 30/360 case). Diagnosis: yield pricing counts nominal coupon periods, not calendar days. Fix: bound relaxed (12% + 0.02y) and the reason documented – the engine was right, the test was wrong.
2. *Hidden failure in benchmark.* 9% of price→yield solves failed. Cause: curve pricing with settle dates before the curve's valuation date, so spread had no effect and the root was unbracketed. Fix: explicit `PricingError`, z-spread skipped (null) in price mode, regression tests added.
