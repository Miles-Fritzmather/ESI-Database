"""Boggy Creek Database_Pagan.xlsx, sheet "All" -> canonical rows.

The sheet has no header row. ``COLUMNS`` is the left-to-right layout (row 0 is
skipped; data starts on Excel row 2). Roles:

    sample    copied onto every output row (sites / samples)
    field     copied onto every output row (field_results, not a lab analyte)
    analyte   melted into lab_results; unit is in ``ANALYTES``
    derived   same as analyte, but the sheet calculated it (ratio, meq, %)
    ignore    real column, not scraped
    drop      spacer / chart column; deleted after the positional read

Special cases
-------------
- No site-code column. ``site_code_raw`` is always empty; injection matches
  registry ``BOG-*`` rows by latitude/longitude.
- ``coordinates`` is one ``"lat, lon"`` cell, split into latitude and longitude.
- Rows are dropped when ``site`` is blank, ``Replicates``, ``<LOD``,
  ``>Upper limit of detection``, a single letter A–I, or one character long.
- ``stream_label`` becomes ``report_reference`` (fallback ``boggy-sheet-all``).
- There is no conductivity column, so ``conductivity_us`` is always empty.
- Sheet "ppm" columns are stored as mg/L. ``ca_hco3_sum`` / ``na_so4_cl_sum``
  use ``meq/L``; the ``*_meq`` columns use ``mEq/L``.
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

# Re-exported: older modules import the helpers from here.
_coerce_numeric = coerce_numeric
_normalize_text = normalize_text

SHEET = "All"

# (internal name, role). Order is the Excel column order.
COLUMNS: list[tuple[str, str]] = [
    ("collection_date", "sample"),          # sample_datetime, date_submitted, date_results_received
    ("sampled_by", "sample"),               # samplers
    ("coordinates", "sample"),              # split "lat, lon" -> latitude, longitude
    ("site_number", "sample"),              # sample_label
    ("site", "sample"),                     # site_name
    ("flow_status", "ignore"),
    ("temp_c", "field"),                    # temperature_c
    ("ph", "field"),
    ("tds_ppm", "field"),                   # tds_mgl
    ("alkalinity_meq", "field"),
    ("bicarbonate_mgl", "analyte"),
    ("total_coliform_mpn", "field"),
    ("ecoli_mpn", "field"),
    ("pct_ecoli_of_total_coliform", "derived"),
    ("li_ppb", "analyte"),
    ("b_ppb", "analyte"),
    ("na_ppm", "analyte"),
    ("mg_ppm", "analyte"),
    ("al_ppb", "analyte"),
    ("si_ppm", "analyte"),
    ("p_ppb", "analyte"),
    ("k_ppm", "analyte"),
    ("ca_ppm", "analyte"),
    ("mn_ppb", "analyte"),
    ("fe_ppb", "analyte"),
    ("ni_ppb", "analyte"),
    ("cu_ppb", "analyte"),
    ("zn_ppb", "analyte"),
    ("as_ppb", "analyte"),
    ("sr_ppb", "analyte"),
    ("f_ppm", "analyte"),
    ("cl_ppm", "analyte"),
    ("no2_ppm", "analyte"),
    ("br_ppm", "analyte"),
    ("no3_ppm", "analyte"),
    ("so4_ppm", "analyte"),
    ("po4_ppm", "analyte"),
    ("charge_balance_pct", "derived"),
    ("comments", "sample"),
    ("sr_status", "ignore"),
    ("sr_justification", "ignore"),
    ("sr_ca_ratio", "derived"),
    ("sr_mg_ratio", "derived"),
    ("ca_mg_ratio", "derived"),
    ("ca_hco3_sum", "derived"),
    ("na_so4_cl_sum", "derived"),
    ("total_samples_for_balance", "ignore"),
    ("balance_within_5pct", "ignore"),
    ("balance_5_to_10pct", "ignore"),
    ("balance_over_10pct", "ignore"),
    ("_meq_label", "drop"),
    ("ca_meq", "derived"),
    ("mg_meq", "derived"),
    ("nak_meq", "derived"),
    ("cl_meq", "derived"),
    ("so4_meq", "derived"),
    ("hco3_meq", "derived"),
    ("_spacer1", "drop"),
    ("total_cations_meq", "derived"),
    ("total_anions_meq", "derived"),
    ("_spacer2", "drop"),
    ("_rel_conc_label", "drop"),
    ("ca_rel", "derived"),
    ("mg_rel", "derived"),
    ("nak_rel", "derived"),
    ("cl_rel", "derived"),
    ("so4_rel", "derived"),
    ("hco3_rel", "derived"),
    ("_spacer3", "drop"),
    ("_spacer4", "drop"),
    ("stream_label", "sample"),             # report_reference
    ("so4_chart", "drop"),
    ("cl_chart", "drop"),
]

# Melted into lab_results, in this order. The analyte name is the internal column name.
ANALYTES: dict[str, str] = {
    "li_ppb": "ppb",
    "b_ppb": "ppb",
    "na_ppm": "mg/L",
    "mg_ppm": "mg/L",
    "al_ppb": "ppb",
    "si_ppm": "mg/L",
    "p_ppb": "ppb",
    "k_ppm": "mg/L",
    "ca_ppm": "mg/L",
    "mn_ppb": "ppb",
    "fe_ppb": "ppb",
    "ni_ppb": "ppb",
    "cu_ppb": "ppb",
    "zn_ppb": "ppb",
    "as_ppb": "ppb",
    "sr_ppb": "ppb",
    "f_ppm": "mg/L",
    "cl_ppm": "mg/L",
    "no2_ppm": "mg/L",
    "br_ppm": "mg/L",
    "no3_ppm": "mg/L",
    "so4_ppm": "mg/L",
    "po4_ppm": "mg/L",
    "bicarbonate_mgl": "mg/L",
}

DERIVED: dict[str, str] = {
    "charge_balance_pct": "%",
    "pct_ecoli_of_total_coliform": "%",
    "sr_ca_ratio": "ratio",
    "sr_mg_ratio": "ratio",
    "ca_mg_ratio": "ratio",
    "ca_hco3_sum": "meq/L",
    "na_so4_cl_sum": "meq/L",
    "ca_meq": "mEq/L",
    "mg_meq": "mEq/L",
    "nak_meq": "mEq/L",
    "cl_meq": "mEq/L",
    "so4_meq": "mEq/L",
    "hco3_meq": "mEq/L",
    "total_cations_meq": "mEq/L",
    "total_anions_meq": "mEq/L",
    "ca_rel": "%",
    "mg_rel": "%",
    "nak_rel": "%",
    "cl_rel": "%",
    "so4_rel": "%",
    "hco3_rel": "%",
}

_NON_SAMPLE_SITES = ("Replicates", "<LOD", ">Upper limit of detection")


def _check_columns() -> None:
    names = [name for name, _role in COLUMNS]
    if len(names) != len(set(names)):
        raise RuntimeError("duplicate column in Boggy COLUMNS")
    roles = {name: role for name, role in COLUMNS}
    for kind, mapping in (("analyte", ANALYTES), ("derived", DERIVED)):
        from_layout = {name for name, role in COLUMNS if role == kind}
        if from_layout != set(mapping):
            raise RuntimeError(f"Boggy {kind} map does not match COLUMNS roles")
        if any(roles[name] != kind for name in mapping):
            raise RuntimeError(f"Boggy {kind} entry has the wrong role")


_check_columns()


def _split_coords(coord_str):
    if pd.isna(coord_str):
        return pd.Series([None, None])
    parts = str(coord_str).split(",")
    if len(parts) != 2:
        return pd.Series([None, None])
    try:
        return pd.Series([float(parts[0].strip()), float(parts[1].strip())])
    except ValueError:
        return pd.Series([None, None])


def _drop_non_sample_rows(df: pd.DataFrame) -> pd.DataFrame:
    df = df[df["site"].notna()].copy()
    df = df[~df["site"].isin(_NON_SAMPLE_SITES)].copy()
    df = df[~df["site"].str.match(r"^[A-I]$", na=False)].copy()
    df = df[df["site"].str.len() > 1].copy()
    return df.reset_index(drop=True)


def _build_raw_dataframe(xlsx_path: str) -> pd.DataFrame:
    df_raw = pd.read_excel(xlsx_path, sheet_name=SHEET, header=None)
    df = df_raw.iloc[1:].copy()
    df.columns = [name for name, _role in COLUMNS]
    df = df.reset_index(drop=True)
    df = df.drop(columns=[name for name, role in COLUMNS if role == "drop"], errors="ignore")
    df = _drop_non_sample_rows(df)
    df[["latitude", "longitude"]] = df["coordinates"].apply(_split_coords)
    df = df.drop(columns=["coordinates"])
    df["collection_date"] = pd.to_datetime(df["collection_date"], errors="coerce")
    return df


def _sample_base(row, site_name: str, sample_dt, sample_label) -> dict:
    sample_key = (
        f"boggy|{site_name}|{sample_dt.isoformat() if pd.notna(sample_dt) else 'unknown'}|"
        f"{sample_label or 'na'}"
    )
    return {
        "site_name": site_name,
        "site_code_raw": None,
        "latitude": row["latitude"],
        "longitude": row["longitude"],
        "watershed": "Boggy Creek",
        "sample_datetime": sample_dt,
        "sample_label": sample_label,
        "sample_key": sample_key,
        "comments": normalize_text(row.get("comments")),
        "samplers": normalize_text(row.get("sampled_by")),
        "ph": row.get("ph"),
        "temperature_c": row.get("temp_c"),
        "conductivity_us": None,
        "tds_mgl": row.get("tds_ppm"),
        "alkalinity_meq": row.get("alkalinity_meq"),
        "total_coliform_mpn": row.get("total_coliform_mpn"),
        "ecoli_mpn": row.get("ecoli_mpn"),
        "lab_name": "Boggy Creek Field/Lab",
        "date_submitted": sample_dt,
        "date_results_received": sample_dt,
        "report_reference": normalize_text(row.get("stream_label")) or "boggy-sheet-all",
        "detection_limit_lower": None,
        "detection_limit_upper": None,
        "method": None,
    }


def parse_all_sheet(xlsx_path: str) -> pd.DataFrame:
    df = _build_raw_dataframe(xlsx_path)
    canonical_rows: list[dict] = []
    for _, row in df.iterrows():
        site_name = normalize_text(row["site"]) or "Unknown Site"
        sample_dt = row["collection_date"]
        sample_label = normalize_text(row["site_number"])
        base = _sample_base(row, site_name, sample_dt, sample_label)

        has_lab_results = False
        for analyte_col, unit in {**ANALYTES, **DERIVED}.items():
            if append_result(
                canonical_rows,
                base,
                analyte=analyte_col,
                value=coerce_numeric(row.get(analyte_col)),
                unit=unit,
            ):
                has_lab_results = True
        if not has_lab_results:
            append_blank(canonical_rows, base)

    return to_canonical_frame(canonical_rows)
