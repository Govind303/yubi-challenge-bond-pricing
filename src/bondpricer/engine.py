"""Request-level API: parse a pricing request, run it, return plain dicts.

Batch pricing isolates failures - one bad row yields an ``error`` entry and
the rest of the batch still gets priced.
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any, Iterable, Mapping

from .curve import ZeroCurve, price_from_curve, z_spread_from_price
from .errors import BondPricerError, PricingError
from .pricing import PriceResult, price_from_yield, settlement_view, yield_from_price
from .termsheet import TermSheet

MODES = ("yield", "price", "curve")
_CENT = Decimal("0.01")


def _money(x: float, face: Decimal) -> str:
    """Settlement amount for ``face`` nominal, rounded half-up to 2dp with Decimal.
    repr(float) is the shortest string that round-trips, so this is deterministic."""
    return str((Decimal(repr(x)) * face / 100).quantize(_CENT, rounding=ROUND_HALF_UP))


class PricingEngine:
    def __init__(self, bonds: Mapping[str, TermSheet], curve: ZeroCurve | None = None):
        self.bonds = dict(bonds)
        self.curve = curve

    # ---- construction -------------------------------------------------
    @classmethod
    def from_files(cls, bonds_path: str | Path, curve_path: str | Path | None = None) -> "PricingEngine":
        raw = json.loads(Path(bonds_path).read_text())
        bonds = {}
        for item in raw:
            ts = TermSheet.from_dict(item)
            if ts.bond_id in bonds:
                raise PricingError(f"duplicate bond_id {ts.bond_id}")
            bonds[ts.bond_id] = ts
        curve = None
        if curve_path:
            c = json.loads(Path(curve_path).read_text())
            curve = ZeroCurve.from_pillars(
                date.fromisoformat(c["valuation_date"]),
                [(float(t), float(r)) for t, r in c["pillars"]],
            )
        return cls(bonds, curve)

    # ---- single request ------------------------------------------------
    def price(self, req: Mapping[str, Any]) -> dict[str, Any]:
        try:
            ts = self.bonds[req["bond_id"]]
        except KeyError:
            raise PricingError(f"unknown bond_id {req.get('bond_id')!r}") from None
        mode = req.get("mode")
        if mode not in MODES:
            raise PricingError(f"mode must be one of {MODES}")
        settle = date.fromisoformat(req["settle"])
        face = Decimal(str(req.get("face", 100)))
        if face <= 0:
            raise PricingError("face must be positive")
        value = float(req["value"])
        comp = req.get("comp")

        out: dict[str, Any] = {"id": req.get("id"), "bond_id": ts.bond_id, "settle": req["settle"], "mode": mode}

        if mode in ("yield", "price"):
            res: PriceResult = (price_from_yield(ts, settle, value, comp) if mode == "yield"
                                else yield_from_price(ts, settle, value, comp))
            out.update(_flatten(res))
            if mode == "price" and self.curve is not None:
                # z-spread is a bonus output: skip it (rather than fail the request) when the
                # curve can't price this settlement date
                if settle >= self.curve.valuation_date:
                    out["z_spread_bps"] = z_spread_from_price(ts, settle, self.curve, value) * 1e4
                else:
                    out["z_spread_bps"] = None
        else:
            if self.curve is None:
                raise PricingError("curve mode needs a curve")
            clean, dirty = price_from_curve(ts, settle, self.curve, value / 1e4)
            acc = settlement_view(ts, settle).accrued
            out.update({"clean": clean, "dirty": dirty, "accrued": acc, "z_spread_bps": value})

        out["settlement_amount"] = _money(out["dirty"], face)
        out["accrued_amount"] = _money(out["accrued"], face)
        return out

    def safe_price(self, req: Mapping[str, Any]) -> dict[str, Any]:
        try:
            return self.price(req)
        except (BondPricerError, KeyError, ValueError, TypeError) as exc:
            return {"id": req.get("id") if isinstance(req, Mapping) else None, "error": f"{type(exc).__name__}: {exc}"}

    # ---- batch ---------------------------------------------------------
    def price_batch(self, reqs: Iterable[Mapping[str, Any]], workers: int = 1) -> list[dict[str, Any]]:
        reqs = list(reqs)
        if workers <= 1 or len(reqs) < 2 * workers:
            return [self.safe_price(r) for r in reqs]
        chunk = max(1, len(reqs) // (workers * 4))
        with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                                 initargs=(self.bonds, self.curve)) as pool:
            return list(pool.map(_worker_price, reqs, chunksize=chunk))   # map keeps input order


def _flatten(r: PriceResult) -> dict[str, float]:
    return {"clean": r.clean, "dirty": r.dirty, "accrued": r.accrued, "yield": r.yield_,
            "macaulay": r.macaulay, "modified": r.modified, "convexity": r.convexity, "dv01": r.dv01}


_ENGINE: PricingEngine | None = None


def _init_worker(bonds: Mapping[str, TermSheet], curve: ZeroCurve | None) -> None:
    global _ENGINE
    _ENGINE = PricingEngine(bonds, curve)


def _worker_price(req: Mapping[str, Any]) -> dict[str, Any]:
    assert _ENGINE is not None
    return _ENGINE.safe_price(req)
