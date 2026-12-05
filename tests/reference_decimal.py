"""Independent reference: textbook discounting in 60-digit Decimal.

It deliberately shares no code with the engine. The flows and exponents are
written out by hand in the tests, so a bug in schedule generation or in the
float loop can't hide by being wrong the same way twice.
"""
from decimal import Decimal, getcontext
from fractions import Fraction

getcontext().prec = 60


def D(x) -> Decimal:
    if isinstance(x, Fraction):
        return Decimal(x.numerator) / Decimal(x.denominator)
    return Decimal(str(x))


def dirty_price(flows, exponents, y, comp):
    base = 1 + D(y) / D(comp)
    return sum(D(cf) * base ** (-D(n)) for cf, n in zip(flows, exponents))


def risk(flows, exponents, y, comp):
    base = 1 + D(y) / D(comp)
    pvs = [D(cf) * base ** (-D(n)) for cf, n in zip(flows, exponents)]
    p = sum(pvs)
    mac = sum(pv * D(n) / D(comp) for pv, n in zip(pvs, exponents)) / p
    cvx = sum(pv * D(n) * (D(n) + 1) for pv, n in zip(pvs, exponents)) / (p * base * base * D(comp) ** 2)
    return p, mac, mac / base, cvx
