from datetime import date
from fractions import Fraction

from bondpricer import DayCount, TermSheet
from bondpricer.calendars import BDC


def make_bond(coupon_pct="5", maturity=date(2030, 6, 15), dated=date(2020, 6, 15), freq=2,
              dc=DayCount.THIRTY_360_US, **kw):
    return TermSheet(kw.pop("bond_id", "T"), Fraction(str(coupon_pct)) / 100, maturity, dated, freq, dc,
                     kw.pop("bdc", BDC.NONE), **kw)
