"""Exceptions. Kept tiny on purpose - callers mostly just need to tell
"your input is bad" apart from "the maths could not find an answer"."""


class BondPricerError(Exception):
    """Base class for everything this package raises on purpose."""


class TermSheetError(BondPricerError):
    """The bond definition is inconsistent or unsupported."""


class PricingError(BondPricerError):
    """Inputs were valid in shape but no sensible price / yield exists."""
