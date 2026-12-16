"""Analyte canonicalization: unit stripping, species grouping, and what stays separate."""

from __future__ import annotations

import analyte_registry as ar


def test_unit_variants_merge_to_one_species():
    for raw in ("ca_mgl", "ca_meq", "ca_mmol", "ca_molar", "ca_ppm", "ca_meq_l"):
        analyte, unit = ar.canonicalize(raw)
        assert analyte == "CA", raw
        assert unit is not None


def test_spelled_out_ion_folds_onto_symbol():
    assert ar.canonicalize("chloride_ppm") == ("CL", "ppm")
    assert ar.canonicalize("bicarbonate")[0] == "HCO3"
    assert ar.canonicalize("bicarbonate_mg_l") == ("HCO3", "mg/L")


def test_solid_medium_stays_separate_from_water():
    assert ar.canonicalize("al_ppb") == ("AL", "ppb")
    assert ar.canonicalize("al_ppb_ng_g") == ("AL (solid)", "ng/g")


def test_isotope_ratio_spellings_merge():
    assert ar.canonicalize("87sr_86sr")[0] == "87Sr/86Sr"
    assert ar.canonicalize("87sr_86sr_ratio2")[0] == "87Sr/86Sr"
    assert ar.canonicalize("sr87_sr86")[0] == "87Sr/86Sr"
    # A different isotope pair is its own analyte.
    assert ar.canonicalize("88sr_84sr_ratio")[0] == "88Sr/84Sr"


def test_ratios_and_methods_are_left_untouched():
    for raw in ("ca_mg_ratio", "charge_balance_pct", "al_icp", "sr_standard_name",
                "saturation_index_w_respect_to_calcite"):
        analyte, unit = ar.canonicalize(raw)
        assert analyte == raw, raw
        assert unit is None
