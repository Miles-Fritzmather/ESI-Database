"""Mirasol extractor date filtering and site-name seeding."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from extractors.watersheds.mirasol_extractor import (
    _mirasol_as_urban_master,
    _mirasol_site_records,
)

INPUTS = Path(__file__).resolve().parents[2] / "inputs" / "Watersheds"
MIRASOL_XLSX = INPUTS / "Mirasol Springs Master Spreadsheet.xlsx"


def test_mirasol_excludes_collection_dates_oct_2025_and_later():
    if not MIRASOL_XLSX.exists():
        return
    urban = _mirasol_as_urban_master(str(MIRASOL_XLSX))
    dated = urban["collection_datetime"].dropna()
    assert dated.empty or dated.max() < pd.Timestamp("2025-10-01")


def test_mirasol_keeps_well_name_as_site_name_even_when_shared_with_replicate():
    """A well + its 'Rep' share a Site Name; that name is the description, not a category."""
    if not MIRASOL_XLSX.exists():
        pytest.skip(f"missing {MIRASOL_XLSX}")
    by_code = {code: name for code, name, _lat, _lon in _mirasol_site_records(str(MIRASOL_XLSX))}
    assert by_code.get("5747310") == "Hamilton Pool Well"
    assert by_code.get("5747310 Rep") == "Hamilton Pool Well"
    assert by_code.get("RCN CS1") == "Roy Creek North Comma Springs 1"


def test_mirasol_codes_drop_ms_prefix_and_fold_case_variants():
    if not MIRASOL_XLSX.exists():
        pytest.skip(f"missing {MIRASOL_XLSX}")
    codes = {code for code, *_ in _mirasol_site_records(str(MIRASOL_XLSX))}
    assert not any(c.startswith("MS ") for c in codes)
    assert "Farm Well" in codes and "Farm well" not in codes
    assert "RCN W3 Rep" in codes


def test_mirasol_private_wells_are_anonymized_everywhere():
    """Owner asked for anonymity: no public well number, owner name, or coordinates."""
    if not MIRASOL_XLSX.exists():
        pytest.skip(f"missing {MIRASOL_XLSX}")
    by_code = {code: (name, lat, lon) for code, name, lat, lon in _mirasol_site_records(str(MIRASOL_XLSX))}
    for code, name in (("PW-1", "Private Well 1"), ("PW-2", "Private Well 2"), ("PW-3", "Private Well 3")):
        assert by_code[code] == (name, None, None)
    leaked = ("5748602", "5748908", "5748913", "shield")
    assert not any(any(t in c.lower() or t in str(n).lower() for t in leaked) for c, (n, _, _) in by_code.items())
    urban = _mirasol_as_urban_master(str(MIRASOL_XLSX))
    text = [str(v).lower() for v in urban.to_numpy().ravel()]
    assert not any(t in v for v in text for t in leaked)
    pw = urban[urban["map_number"].astype(str).str.startswith("PW-")]
    assert len(pw) == 5 and pw["latitude"].isna().all() and pw["longitude"].isna().all()
