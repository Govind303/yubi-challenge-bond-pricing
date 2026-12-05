"""Term sheet model + exact cash-flow generation.

Money amounts here are ``Fraction`` per 100 of face value. They are exact; the
float conversion happens later, once, when a pricing "view" is built.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from fractions import Fraction
from functools import lru_cache
from typing import Any, Mapping

from .calendars import BDC, Calendar
from .daycount import DayCount, year_fraction
from .errors import TermSheetError
from .schedule import VALID_FREQS, Period, build_periods


@dataclass(frozen=True)
class CashFlow:
    period: Period
    pay_date: date          # business-day adjusted
    coupon: Fraction        # per 100 face
    redemption: Fraction    # per 100 face (non-zero on the last flow only)

    @property
    def amount(self) -> Fraction:
        return self.coupon + self.redemption


@dataclass(frozen=True)
class TermSheet:
    bond_id: str
    coupon_rate: Fraction            # annual, as a fraction (0.0575 == 5.75%)
    maturity: date
    dated_date: date                 # accrual starts here (not always the issue date)
    freq: int                        # coupons per year
    day_count: DayCount
    bdc: BDC = BDC.FOLLOWING
    calendar: Calendar = Calendar()
    eom: bool = False
    stub: str = "short"
    redemption: Fraction = Fraction(100)

    def __post_init__(self) -> None:
        if self.freq not in VALID_FREQS:
            raise TermSheetError(f"{self.bond_id}: freq must be one of {VALID_FREQS}")
        if self.coupon_rate < 0:
            raise TermSheetError(f"{self.bond_id}: negative coupon")
        if self.redemption <= 0:
            raise TermSheetError(f"{self.bond_id}: redemption must be positive")
        if self.maturity <= self.dated_date:
            raise TermSheetError(f"{self.bond_id}: maturity must be after dated date")
        if self.stub == "long" and self.day_count is DayCount.ACT_ACT_ICMA:
            # a long stub has two quasi-periods under ICMA; not worth faking it
            raise TermSheetError(f"{self.bond_id}: long stub + ACT/ACT ICMA is not supported")

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> "TermSheet":
        try:
            cal = Calendar(
                d.get("calendar", "WEEKENDS"),
                frozenset(date.fromisoformat(h) for h in d.get("holidays", [])),
            )
            return cls(
                bond_id=str(d["bond_id"]),
                # via str() so 7.1 becomes exactly 71/10 and not the binary float
                coupon_rate=Fraction(str(d["coupon_pct"])) / 100,
                maturity=date.fromisoformat(d["maturity"]),
                dated_date=date.fromisoformat(d["dated_date"]),
                freq=int(d["freq"]),
                day_count=DayCount(d["day_count"]),
                bdc=BDC(d.get("bdc", "following")),
                calendar=cal,
                eom=bool(d.get("eom", False)),
                stub=d.get("stub", "short"),
                redemption=Fraction(str(d.get("redemption", 100))),
            )
        except (KeyError, ValueError) as exc:
            raise TermSheetError(f"bad term sheet {d.get('bond_id', '?')}: {exc!r}") from exc


@lru_cache(maxsize=8192)
def cash_flows(ts: TermSheet) -> tuple[CashFlow, ...]:
    periods = build_periods(ts.dated_date, ts.maturity, ts.freq, ts.eom, ts.stub)
    out = []
    last = len(periods) - 1
    for i, p in enumerate(periods):
        yf = year_fraction(ts.day_count, p.start, p.end, p.ref_start, p.ref_end, ts.freq)
        coupon = 100 * ts.coupon_rate * yf
        out.append(CashFlow(p, ts.calendar.adjust(p.end, ts.bdc), coupon,
                            ts.redemption if i == last else Fraction(0)))
    return tuple(out)


@lru_cache(maxsize=8192)
def period_ends(ts: TermSheet) -> tuple[date, ...]:
    return tuple(cf.period.end for cf in cash_flows(ts))
