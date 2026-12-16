"""Urban Watershed MasterData workbook, sheet "MASTER" -> canonical rows.

Headerless read: the first four rows are titles, data starts on Excel row 5
(``iloc[4:]``). ``URBAN_MASTER_COLUMN_NAMES`` is the left-to-right layout.
Banner HS is the same layout with two inserted columns; it reuses this list
and :func:`urban_master_dataframe_to_canonical`.

Where non-chemistry columns go
------------------------------
    sample_name              site_name (fallback: site_classification)
    map_number               site_code_raw  — registry code ("Christian et al., 2011 Map Number")
    sample_id_2020           sample_label (fallback: map_number)
    collection_datetime      sample_datetime and date_submitted
    cation_analysis_date     date_results_received
    data_source              report_reference
    watershed, latitude, longitude, ph, temp_deg_c, conductivity_us, comments, samplers
                             copied onto the sample / field row

Not scraped (kept so the positional layout, and Banner's indexes, stay aligned):
    qc, filtered_unfiltered, flow_condition, anion_analysis_date

Chemistry columns are melted by :func:`_master_analyte_specs`. ``lab_name`` is
not one cell per sample: each analyte is signed by the lab column named in
that spec (cation_lab, anion_lab, hco3_lab, or f_lab).

Special cases
-------------
- Fluoride concentration (``f_mgl``) is signed by ``f_lab``. Fluoride's
  molar / mmol / meq columns are signed by ``anion_lab`` like the other anions.
- ``sr_standard_name`` is text. It is stored on ``lab_results.method`` with a
  null value, not as a number.
- There is no TDS, alkalinity, or coliform column; those field columns stay empty.
"""

from __future__ import annotations

import pandas as pd  # type: ignore

from .columns import (
    append_blank,
    append_result,
    coerce_numeric,
    normalize_text,
    to_canonical_frame,
)

SHEET = "MASTER"
HEADER_ROWS = 4  # data starts at iloc[4:]

# Positional names. Do not reorder: Banner maps Excel indexes onto this list.
URBAN_MASTER_COLUMN_NAMES = [
    # identity / visit
    "watershed",
    "site_classification",       # site_name fallback only
    "sample_name",               # site_name
    "map_number",                # site_code_raw
    "sample_id_2020",            # sample_label
    "qc",                        # not scraped
    "collection_datetime",
    "filtered_unfiltered",       # not scraped
    "flow_condition",            # not scraped
    "conductivity_us",
    "ph",
    "temp_deg_c",
    "charge_balance_pct",
    # cation and anion concentrations, then the lab / date columns that sign them
    "sr_mgl", "ca_mgl", "mg_mgl", "na_mgl", "k_mgl",
    "cation_analysis_date",
    "cation_lab",
    "so4_mgl", "cl_mgl", "hco3_mgl", "no3_mgl", "f_mgl",
    "anion_analysis_date",       # not scraped (date_results_received is the cation date)
    "anion_lab",
    "hco3_lab",
    "f_lab",
    # derived forms of the same ions: molar, mmol/L, meq/L
    "sr_molar", "ca_molar", "mg_molar", "na_molar", "k_molar",
    "so4_molar", "cl_molar", "hco3_molar", "no3_molar", "f_molar",
    "sr_mmol", "ca_mmol", "mg_mmol", "na_mmol", "k_mmol",
    "so4_mmol", "cl_mmol", "hco3_mmol", "no3_mmol", "f_mmol",
    "sr_meq", "ca_meq", "mg_meq", "na_meq", "k_meq",
    "so4_meq", "cl_meq", "hco3_meq", "no3_meq", "f_meq",
    # Sr isotope
    "sr87_sr86", "sr_2sigma", "sr_standard_value", "sr_standard_name",
    "latitude", "longitude",
    "samplers", "data_source", "comments",
    # extra anions, then trace elements
    "br_ppm", "no2_ppm", "po4_ppm",
    "li_ppb", "b_ppb", "al_ppb", "si_ppb", "p_ppb",
    "ti_ppb", "v_ppb", "cr_ppb", "mn_ppb", "fe_ppb", "co_ppb", "ni_ppb", "cu_ppb", "zn_ppb",
    "as_ppb", "se_ppb", "rb_ppb", "zr_ppb", "mo_ppb", "ag_ppb", "cd_ppb", "sn_ppb", "sb_ppb", "cs_ppb",
    "ba_ppb", "tl_ppb", "pb_ppb", "bi_ppb", "th_ppb", "u_ppb",
    "caffeine_ngl", "caffeine_ppm",
]

NOT_SCRAPED = ("qc", "filtered_unfiltered", "flow_condition", "anion_analysis_date")

CATION_LAB = "cation_lab"
ANION_LAB = "anion_lab"
HCO3_LAB = "hco3_lab"
F_LAB = "f_lab"

# Concentrations: internal column -> (unit, lab column).
# f_mgl is the exception: the mg/L cell is signed by f_lab, not anion_lab.
_CONCENTRATIONS: dict[str, tuple[str, str]] = {
    "sr_mgl": ("mg/L", CATION_LAB),
    "ca_mgl": ("mg/L", CATION_LAB),
    "mg_mgl": ("mg/L", CATION_LAB),
    "na_mgl": ("mg/L", CATION_LAB),
    "k_mgl": ("mg/L", CATION_LAB),
    "so4_mgl": ("mg/L", ANION_LAB),
    "cl_mgl": ("mg/L", ANION_LAB),
    "hco3_mgl": ("mg/L", HCO3_LAB),
    "no3_mgl": ("mg/L", ANION_LAB),
    "f_mgl": ("mg/L", F_LAB),
    "br_ppm": ("mg/L", ANION_LAB),
    "no2_ppm": ("mg/L", ANION_LAB),
    "po4_ppm": ("mg/L", ANION_LAB),
    "li_ppb": ("ppb", CATION_LAB),
    "b_ppb": ("ppb", CATION_LAB),
    "al_ppb": ("ppb", CATION_LAB),
    "si_ppb": ("ppb", CATION_LAB),
    "p_ppb": ("ppb", CATION_LAB),
    "ti_ppb": ("ppb", CATION_LAB),
    "v_ppb": ("ppb", CATION_LAB),
    "cr_ppb": ("ppb", CATION_LAB),
    "mn_ppb": ("ppb", CATION_LAB),
    "fe_ppb": ("ppb", CATION_LAB),
    "co_ppb": ("ppb", CATION_LAB),
    "ni_ppb": ("ppb", CATION_LAB),
    "cu_ppb": ("ppb", CATION_LAB),
    "zn_ppb": ("ppb", CATION_LAB),
    "as_ppb": ("ppb", CATION_LAB),
    "se_ppb": ("ppb", CATION_LAB),
    "rb_ppb": ("ppb", CATION_LAB),
    "zr_ppb": ("ppb", CATION_LAB),
    "mo_ppb": ("ppb", CATION_LAB),
    "ag_ppb": ("ppb", CATION_LAB),
    "cd_ppb": ("ppb", CATION_LAB),
    "sn_ppb": ("ppb", CATION_LAB),
    "sb_ppb": ("ppb", CATION_LAB),
    "cs_ppb": ("ppb", CATION_LAB),
    "ba_ppb": ("ppb", CATION_LAB),
    "tl_ppb": ("ppb", CATION_LAB),
    "pb_ppb": ("ppb", CATION_LAB),
    "bi_ppb": ("ppb", CATION_LAB),
    "th_ppb": ("ppb", CATION_LAB),
    "u_ppb": ("ppb", CATION_LAB),
    "caffeine_ngl": ("ng/L", ANION_LAB),
    "caffeine_ppm": ("mg/L", ANION_LAB),
}

# Ions that also have _molar / _mmol / _meq columns. Fluoride is in the anion
# group here, so those derived columns use anion_lab even though f_mgl uses f_lab.
_CATION_IONS = ("sr", "ca", "mg", "na", "k")
_ANION_IONS = ("so4", "cl", "no3", "f")

_DERIVED_FORMS = (("molar", "M"), ("mmol", "mmol/L"), ("meq", "mEq/L"))

# One-off analytes that are not a concentration column above.
_OTHER_ANALYTES: dict[str, tuple[str, str]] = {
    "charge_balance_pct": ("%", CATION_LAB),
    "sr87_sr86": ("ratio", CATION_LAB),
    "sr_2sigma": ("2σ", CATION_LAB),
    "sr_standard_value": ("ratio", CATION_LAB),
}


def _master_analyte_specs() -> dict[str, tuple[str, str]]:
    """Internal column -> (unit, lab column)."""
    specs = dict(_CONCENTRATIONS)
    for ion in _CATION_IONS:
        for suffix, unit in _DERIVED_FORMS:
            specs[f"{ion}_{suffix}"] = (unit, CATION_LAB)
    for ion in _ANION_IONS:
        for suffix, unit in _DERIVED_FORMS:
            specs[f"{ion}_{suffix}"] = (unit, ANION_LAB)
    for suffix, unit in _DERIVED_FORMS:
        specs[f"hco3_{suffix}"] = (unit, HCO3_LAB)
    specs.update(_OTHER_ANALYTES)
    return specs


def _check_layout() -> None:
    missing = [name for name in NOT_SCRAPED if name not in URBAN_MASTER_COLUMN_NAMES]
    if missing:
        raise RuntimeError(f"NOT_SCRAPED columns missing from the urban layout: {missing}")
    if URBAN_MASTER_COLUMN_NAMES[65] != "samplers":
        raise RuntimeError("Banner's absent-samplers index assumes urban column 65 is samplers")


_check_layout()


def urban_master_dataframe_to_canonical(
    df: pd.DataFrame, sample_key_prefix: str, report_reference_default: str
) -> pd.DataFrame:
    analyte_specs = _master_analyte_specs()
    canonical_rows: list[dict] = []
    for _, row in df.iterrows():
        watershed = normalize_text(row.get("watershed"))
        site_name = (
            normalize_text(row.get("sample_name"))
            or normalize_text(row.get("site_classification"))
            or "Unknown Site"
        )
        sample_dt = row.get("collection_datetime")
        sample_label = normalize_text(row.get("sample_id_2020")) or normalize_text(row.get("map_number"))
        sample_key = (
            f"{sample_key_prefix}|{site_name}|"
            f"{sample_dt.isoformat() if pd.notna(sample_dt) else 'unknown'}|{sample_label or 'na'}"
        )
        base = {
            "site_name": site_name,
            "site_code_raw": normalize_text(row.get("map_number")),
            "latitude": row.get("latitude"),
            "longitude": row.get("longitude"),
            "watershed": watershed,
            "sample_datetime": sample_dt,
            "sample_label": sample_label,
            "sample_key": sample_key,
            "comments": normalize_text(row.get("comments")),
            "samplers": normalize_text(row.get("samplers")),
            "ph": row.get("ph"),
            "temperature_c": row.get("temp_deg_c"),
            "conductivity_us": row.get("conductivity_us"),
            "tds_mgl": None,
            "alkalinity_meq": None,
            "total_coliform_mpn": None,
            "ecoli_mpn": None,
            "date_submitted": row.get("collection_datetime"),
            "date_results_received": row.get("cation_analysis_date"),
            "report_reference": normalize_text(row.get("data_source")) or report_reference_default,
            "detection_limit_lower": None,
            "detection_limit_upper": None,
            "method": None,
        }

        has_lab_results = False
        for analyte_col, (unit, lab_col) in analyte_specs.items():
            if append_result(
                canonical_rows,
                base,
                analyte=analyte_col,
                value=coerce_numeric(row.get(analyte_col), strip_percent=False),
                unit=unit,
                lab_name=normalize_text(row.get(lab_col)) or "Unknown Lab",
                method=None,
            ):
                has_lab_results = True

        # Text, not a number: the standard's name rides along on method.
        std_name = normalize_text(row.get("sr_standard_name"))
        if std_name:
            has_lab_results = True
            canonical_rows.append(
                {
                    **base,
                    "lab_name": normalize_text(row.get(CATION_LAB)) or "Unknown Lab",
                    "analyte": "sr_standard_name",
                    "value": None,
                    "unit": None,
                    "method": std_name,
                }
            )

        if not has_lab_results:
            append_blank(canonical_rows, base, lab_name=None)

    return to_canonical_frame(canonical_rows)


def parse_master_sheet(xlsx_path: str) -> pd.DataFrame:
    df_raw = pd.read_excel(xlsx_path, sheet_name=SHEET, header=None)
    df = df_raw.iloc[HEADER_ROWS:].copy()
    df.columns = URBAN_MASTER_COLUMN_NAMES
    df = df.reset_index(drop=True)
    df["collection_datetime"] = pd.to_datetime(df["collection_datetime"], errors="coerce")
    df["cation_analysis_date"] = pd.to_datetime(df["cation_analysis_date"], errors="coerce")
    df["anion_analysis_date"] = pd.to_datetime(df["anion_analysis_date"], errors="coerce")
    return urban_master_dataframe_to_canonical(df, "master", "master-sheet")
