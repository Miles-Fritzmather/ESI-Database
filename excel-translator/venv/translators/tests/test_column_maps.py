"""Column maps stay aligned with the layout they document."""

from __future__ import annotations

from extractors.watersheds.banner_hs_extractor import excel_index_for_urban_column
from extractors.watersheds.master_extractor import (
    URBAN_MASTER_COLUMN_NAMES,
    _master_analyte_specs,
)


def test_banner_excel_indexes_match_the_inserted_column_shift():
    # Two extra Excel columns at indexes 7 and 8; samplers (urban 65) is absent.
    assert excel_index_for_urban_column(0) == 0
    assert excel_index_for_urban_column(6) == 6
    assert excel_index_for_urban_column(7) == 9
    assert excel_index_for_urban_column(64) == 66
    assert URBAN_MASTER_COLUMN_NAMES[65] == "samplers"
    assert excel_index_for_urban_column(65) is None
    assert excel_index_for_urban_column(66) == 67
    last = len(URBAN_MASTER_COLUMN_NAMES) - 1
    assert excel_index_for_urban_column(last) == 103


def test_fluoride_concentration_uses_f_lab_but_derived_forms_use_anion_lab():
    specs = _master_analyte_specs()
    assert specs["f_mgl"] == ("mg/L", "f_lab")
    assert specs["f_molar"][1] == "anion_lab"
    assert specs["f_meq"][1] == "anion_lab"
    assert specs["hco3_mgl"][1] == "hco3_lab"
    assert specs["hco3_meq"][1] == "hco3_lab"
    assert specs["ca_mgl"][1] == "cation_lab"
    assert "sr_standard_name" not in specs
