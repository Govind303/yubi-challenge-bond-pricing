import json
import subprocess
import sys
from pathlib import Path

import pytest

from bondpricer import PricingEngine, PricingError, TermSheetError
from bondpricer.termsheet import TermSheet

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def test_sample_data_loads_and_prices():
    e = PricingEngine.from_files(DATA / "bonds.json", DATA / "curve.json")
    assert len(e.bonds) == 11
    out = e.price({"bond_id": "SAMPLE-EXCEL-2017", "settle": "2008-02-15", "mode": "yield", "value": 0.065})
    assert out["clean"] == pytest.approx(94.63436162, abs=5e-9)


def test_price_mode_adds_z_spread_when_curve_present():
    e = PricingEngine.from_files(DATA / "bonds.json", DATA / "curve.json")
    out = e.price({"bond_id": "SAMPLE-UST-2034", "settle": "2026-12-08", "mode": "price", "value": 94.5})
    assert "z_spread_bps" in out and out["yield"] > 0.05


def test_old_settlement_skips_z_spread_but_still_prices():
    e = PricingEngine.from_files(DATA / "bonds.json", DATA / "curve.json")
    ok = e.price({"bond_id": "SAMPLE-EXCEL-2017", "settle": "2008-02-15", "mode": "price", "value": 94.6})
    assert ok["z_spread_bps"] is None and ok["yield"] > 0
    with pytest.raises(PricingError):
        e.price({"bond_id": "SAMPLE-EXCEL-2017", "settle": "2008-02-15", "mode": "curve", "value": 0})


def test_curve_mode_needs_curve():
    e = PricingEngine.from_files(DATA / "bonds.json")
    with pytest.raises(PricingError):
        e.price({"bond_id": "SAMPLE-UST-2034", "settle": "2026-12-08", "mode": "curve", "value": 0})


@pytest.mark.parametrize("patch", [{"freq": 5}, {"coupon_pct": -1}, {"maturity": "2020-01-01"},
                                   {"day_count": "ACT/999"}, {"stub": "long", "day_count": "ACT/ACT_ICMA"}])
def test_bad_term_sheets(patch):
    base = {"bond_id": "B", "coupon_pct": 5, "maturity": "2030-01-01", "dated_date": "2025-01-01",
            "freq": 2, "day_count": "30/360US"}
    with pytest.raises(TermSheetError):
        TermSheet.from_dict({**base, **patch})


def test_duplicate_bond_ids_rejected(tmp_path):
    b = {"bond_id": "B", "coupon_pct": 5, "maturity": "2030-01-01", "dated_date": "2025-01-01",
         "freq": 2, "day_count": "30/360US"}
    f = tmp_path / "b.json"
    f.write_text(json.dumps([b, b]))
    with pytest.raises(PricingError):
        PricingEngine.from_files(f)


def test_cli_run_end_to_end(tmp_path):
    out = tmp_path / "res.json"
    env = {"PYTHONPATH": f"{ROOT / 'src'}:{ROOT}", "PATH": "/usr/bin:/bin"}
    p = subprocess.run([sys.executable, "-m", "bondpricer.cli", "run", "--data", str(DATA), "--out", str(out)],
                       capture_output=True, text=True, env=env, cwd=ROOT)
    assert p.returncode == 0, p.stderr
    assert "round-trip yield error" in p.stdout
    assert len(json.loads(out.read_text())) == 16
