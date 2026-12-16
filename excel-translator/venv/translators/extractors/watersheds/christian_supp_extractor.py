"""Christian Supp Data.xlsx, sheet "Geochemical Data" -> canonical rows.

The header is Excel row 8 (``header=7``). Unlike the other workbooks, this
sheet is not a fixed analyte list: every numeric column that is not listed
below is melted into lab_results. The stored analyte is a slug of the header
(``Ca (ppm)`` -> ``ca_ppm``) and the unit is inferred from the header text
by :func:`_infer_unit` (first match wins):

    header contains                         unit
    delta 18O / SMOW                        ‰
    charge balance, /T.D.S. (%), (%)        %
    saturation index                        SI
    ppb, (ng/g)                             ppb
    ppm, (ug/g), (mg/l)                     mg/L
    milli + molar                           mmol/L
    molar + x1000                           mM_ratio
    ratio + sr, standard error, 2se         ratio
    titration + ml                          mL
    anything else                           value

ND, ND1, BDL, NA, and N/A are treated as missing.

Special cases
-------------
- Rows with a blank Sample Number are dropped. A site description of
  ``Water Samples`` is a section label, not a sample, and is dropped.
- ``Alkalinity ppm (mg/L)`` is stored as analyte ``alkalinity_mgl`` (not a
  slug of the header). It is not copied onto ``field_results.alkalinity_meq``.
- ``Total Dissolved Solids ppm (mg/L)`` is ``field_results.tds_mgl`` only.
- Conductivity stored is the *final adjusted* column. The initial field
  conductivity column is ignored.
- ``Map Number`` is ``site_code_raw``. ``sample_label`` prefers Map Number,
  then Sample Number.
- Watershed is whichever header contains both "water" and "shed".
- Any header containing "filtration" is ignored.
- Notes, flow type, and the cation technique are joined into ``comments``.
  The technique string is also ``lab_name``.
"""

from __future__ import annotations

import re

import pandas as pd  # type: ignore

from .columns import (
    append_blank,
    append_result,
    coerce_numeric,
    normalize_text,
    slug_header,
    to_canonical_frame,
)

SHEET = "Geochemical Data"
HEADER_ROW = 7  # 0-based; Excel row 8

SITE_DESCRIPTION = "Sample Site Description"
SAMPLE_NUMBER = "Sample Number"
MAP_NUMBER = "Map Number"
COLLECTION_DATE = "Collection Date"
TDS_COLUMN = "Total Dissolved Solids ppm (mg/L)"
ALKALINITY_COLUMN = "Alkalinity ppm (mg/L)"  # stored as analyte alkalinity_mgl

# Copied onto the sample / field row, never melted.
IDENTITY_COLUMNS = (
    SAMPLE_NUMBER,
    SITE_DESCRIPTION,
    MAP_NUMBER,
    COLLECTION_DATE,
    "pH",
    "Temp. (°C)",
    "Final (adjusted) Conductivity (microSiemens per cm)",  # conductivity_us; the initial column is ignored
    "Cation Analysis Date",       # date_submitted
    "Cation Analysis Technique",  # lab_name, and prefixed into comments
    "Anion Analysis Date",        # date_results_received
    "Latitude (decimal degrees - North)",
    "Longitude (decimal degrees - West)",
    "Notes",
    "Flow- Type",                 # prefixed into comments
)

# Not melted and not stored.
IGNORED_COLUMNS = (
    "Time (24 hr time)",
    "Initial (field) Conductivity (microSiemens per cm)",
    "GPS Accuracy + / - (meters)",
    "Underlying Bedrock Unit",
    "Soil Series Abbreviation",
    "Soil Series Description",
)

_BLANK_TOKENS = frozenset({"ND", "ND1", "BDL", "NA", "N/A"})


def _coerce(val):
    return coerce_numeric(val, strip_percent=False, blank_tokens=_BLANK_TOKENS)


def _infer_unit(header: str) -> str:
    h = str(header).lower()
    if "delta 18o" in h or "smow" in h:
        return "‰"
    if "charge balance" in h or "/t.d.s. (%)" in h or "(%)" in h:
        return "%"
    if "saturation index" in h:
        return "SI"
    if "ppb" in h or "(ng/g)" in h:
        return "ppb"
    if "ppm" in h or "(ug/g)" in h or "(mg/l)" in h:
        return "mg/L"
    if "milli" in h and "molar" in h:
        return "mmol/L"
    if "molar" in h and "x1000" in h:
        return "mM_ratio"
    if "ratio" in h and "sr" in h:
        return "ratio"
    if "standard error" in h or "2se" in h:
        return "ratio"
    if "titration" in h and "ml" in h:
        return "mL"
    return "value"


def _watershed_column(df: pd.DataFrame) -> str | None:
    for c in df.columns:
        cl = str(c).lower().replace(" ", "")
        if "water" in cl and "shed" in cl:
            return c
    return None


def _columns_not_melted(df: pd.DataFrame, watershed_col: str | None) -> set:
    """Identity, ignored, watershed, and any filtration column. TDS and alkalinity are excluded in the loop."""
    skip = set(IDENTITY_COLUMNS) | set(IGNORED_COLUMNS)
    if watershed_col:
        skip.add(watershed_col)
    for c in df.columns:
        if c and "filtration" in str(c).lower():
            skip.add(c)
    return {c for c in skip if c}


def parse_geochemical_sheet(xlsx_path: str) -> pd.DataFrame:
    df = pd.read_excel(xlsx_path, sheet_name=SHEET, header=HEADER_ROW)
    df.columns = [re.sub(r"\s+", " ", str(c).replace("\n", " ")).strip() for c in df.columns]

    if SAMPLE_NUMBER not in df.columns or SITE_DESCRIPTION not in df.columns:
        raise ValueError("Christian Supp sheet missing expected header row (Sample Number / Site Description)")

    mask = df[SAMPLE_NUMBER].notna() & (df[SAMPLE_NUMBER].astype(str).str.strip() != "")
    mask &= df[SITE_DESCRIPTION].fillna("").astype(str).str.strip() != "Water Samples"
    df = df.loc[mask].copy()

    watershed_col = _watershed_column(df)
    cation_date_col = "Cation Analysis Date" if "Cation Analysis Date" in df.columns else None
    anion_date_col = "Anion Analysis Date" if "Anion Analysis Date" in df.columns else None
    technique_col = "Cation Analysis Technique" if "Cation Analysis Technique" in df.columns else None
    if cation_date_col:
        df[cation_date_col] = pd.to_datetime(df[cation_date_col], errors="coerce")
    if anion_date_col:
        df[anion_date_col] = pd.to_datetime(df[anion_date_col], errors="coerce")
    df[COLLECTION_DATE] = pd.to_datetime(df.get(COLLECTION_DATE), errors="coerce")

    skip_analyte = _columns_not_melted(df, watershed_col)
    lat_col = "Latitude (decimal degrees - North)"
    lon_col = "Longitude (decimal degrees - West)"

    canonical_rows: list[dict] = []
    for _, row in df.iterrows():
        site_name = normalize_text(row.get(SITE_DESCRIPTION)) or "Unknown Site"
        label = normalize_text(row.get(MAP_NUMBER)) or normalize_text(row.get(SAMPLE_NUMBER))
        sample_dt = row.get(COLLECTION_DATE)
        sid = normalize_text(row.get(SAMPLE_NUMBER)) or "na"
        sample_key = (
            f"christian_supp|{sid}|{sample_dt.isoformat() if pd.notna(sample_dt) else 'unknown'}|{label or 'na'}"
        )

        comments_parts = []
        if technique_col:
            technique = normalize_text(row.get(technique_col))
            if technique:
                comments_parts.append(f"Technique: {technique}")
        notes = normalize_text(row.get("Notes"))
        if notes:
            comments_parts.append(notes)
        flow = normalize_text(row.get("Flow- Type")) if "Flow- Type" in df.columns else None
        if flow:
            comments_parts.append(f"Flow: {flow}")

        base = {
            "site_name": site_name,
            "site_code_raw": normalize_text(row.get(MAP_NUMBER)),
            "latitude": row.get(lat_col) if lat_col in df.columns else None,
            "longitude": row.get(lon_col) if lon_col in df.columns else None,
            "watershed": normalize_text(row.get(watershed_col)) if watershed_col else None,
            "sample_datetime": sample_dt,
            "sample_label": label,
            "sample_key": sample_key,
            "comments": " | ".join(comments_parts) if comments_parts else None,
            "ph": row.get("pH"),
            "temperature_c": row.get("Temp. (°C)"),
            "conductivity_us": row.get("Final (adjusted) Conductivity (microSiemens per cm)"),
            "tds_mgl": row.get(TDS_COLUMN) if TDS_COLUMN in df.columns else None,
            "alkalinity_meq": None,
            "total_coliform_mpn": None,
            "ecoli_mpn": None,
            "lab_name": normalize_text(row.get(technique_col)) if technique_col else "Christian Supp (Geochemical)",
            "date_submitted": row.get(cation_date_col) if cation_date_col else sample_dt,
            "date_results_received": row.get(anion_date_col) if anion_date_col else row.get(cation_date_col),
            "report_reference": "christian-supp-geochemical",
            "detection_limit_lower": None,
            "detection_limit_upper": None,
            "method": None,
        }

        has_any_result = False
        if ALKALINITY_COLUMN in df.columns:
            if append_result(
                canonical_rows,
                base,
                analyte="alkalinity_mgl",
                value=_coerce(row.get(ALKALINITY_COLUMN)),
                unit="mg/L",
            ):
                has_any_result = True

        for col in df.columns:
            if col in skip_analyte or col is None:
                continue
            if col == TDS_COLUMN or col == ALKALINITY_COLUMN:
                continue
            if append_result(
                canonical_rows,
                base,
                analyte=slug_header(col),
                value=_coerce(row.get(col)),
                unit=_infer_unit(col),
            ):
                has_any_result = True

        if not has_any_result:
            append_blank(canonical_rows, base, lab_name=None)

    return to_canonical_frame(canonical_rows)
