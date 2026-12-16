"""Libbing Master Data 05.13.26.xlsx, sheet "Charge Balance" -> canonical rows.

Header is row 1. Keys below are the Excel headers.

Special cases
-------------
- ``Site Number`` (e.g. ``ONC 20.2``) is the location: it becomes ``site_name``,
  ``site_code_raw``, and ``sample_label``. ``Site`` (``US`` / ``DS``) is only the
  tracer position and is prefixed into comments (``Position: US``).
- Rows whose Site is blank, or whose Site contains ``rep``, are dropped.
- ``Coordinates`` is one ``"lat, lon"`` cell, split like Boggy.
- ICP-MS headers (``7->7Li[NG]``) are stored as ``<element>_icp`` (``li_icp``),
  not as a slug of the whole header. Other chemistry headers are slugged
  (``F (ppm)`` -> ``f_ppm``).
- Coliform and E. coli headers are matched by prefix (``Total Coliform…``,
  ``E. coli…``) because the full header text is not stable.
- Watershed is the constant ``Libbing / ONC``.
"""

from __future__ import annotations

import re

import pandas as pd  # type: ignore

from .columns import append_blank, append_result, coerce_numeric, normalize_text, to_canonical_frame

SHEET = "Charge Balance"

# Excel header -> unit. Emit order is this order. Analyte names are assigned
# in `_analyte_name` (ICP columns get an `_icp` suffix; the rest are slugged).
ANALYTES: dict[str, str] = {
    "7->7Li[NG]": "ppb",
    "11->11B[NG]": "ppb",
    "23->23Na[NG]": "mg/L",
    "24->24Mg[He]": "mg/L",
    "27->27Al[He]": "ppb",
    "28->28Si[H2]": "mg/L",
    "31->31P[NG]": "ppb",
    "39->39K[He]": "mg/L",
    "44->44Ca[He]": "mg/L",
    "55->55Mn[NG]": "ppb",
    "56->56Fe[He]": "ppb",
    "60->60Ni[NG]": "ppb",
    "63->63Cu[NG]": "ppb",
    "66->66Zn[NG]": "ppb",
    "75->75As[He]": "ppb",
    "88->88Sr[NG]": "ppb",
    "F (ppm)": "mg/L",
    "Chloride (ppm)": "mg/L",
    "Nitrite (ppm)": "mg/L",
    "Bromide (ppm)": "mg/L",
    "Nitrate (ppm)": "mg/L",
    "Sulfate (ppm)": "mg/L",
    "Phosphate (ppm)": "mg/L",
    "Bicarbonate": "mg/L",
}

DERIVED: dict[str, str] = {
    "Charge balance (%)": "%",
    "Sr/Ca": "ratio",
    "Sr/Mg": "ratio",
    "Ca/Mg": "ratio",
    "Ca +HCO3": "meq/L",
    "Na+SO4+CL": "meq/L",
}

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


def _first_col(row, prefix: str):
    """First cell whose header starts with ``prefix`` (coliform headers vary)."""
    for key in row.index:
        if str(key).startswith(prefix):
            return row.get(key)
    return None


def _analyte_name(header: str) -> str:
    m = re.match(r"^\d+->(\d+)([A-Za-z]+)", header)
    if m:
        return f"{m.group(2).lower()}_icp"
    return re.sub(r"[^\w]+", "_", header.lower()).strip("_")


def _load_charge_balance(xlsx_path: str) -> pd.DataFrame:
    df = pd.read_excel(xlsx_path, sheet_name=SHEET, header=0)
    df.columns = [str(c).strip() for c in df.columns]
    df = df[df["Site"].notna()].copy()
    site = df["Site"].astype(str).str.strip()
    df = df[~site.str.lower().isin(["blank", "nan"])].copy()
    df = df[~site.str.contains(r"\brep\b", case=False, na=False)].copy()
    df["collection_date"] = pd.to_datetime(df["Date"], errors="coerce")
    if "Coordinates" in df.columns:
        df[["latitude", "longitude"]] = df["Coordinates"].apply(_split_coords)
    else:
        df["latitude"] = None
        df["longitude"] = None
    return df.reset_index(drop=True)


def parse_charge_balance_sheet(xlsx_path: str) -> pd.DataFrame:
    df = _load_charge_balance(xlsx_path)
    canonical_rows: list[dict] = []

    for _, row in df.iterrows():
        site_code_raw = normalize_text(row.get("Site Number"))
        position = normalize_text(row.get("Site"))
        site_name = site_code_raw or position or "Unknown Site"
        sample_dt = row.get("collection_date")
        sample_key = (
            f"libbing|{position or site_name}|"
            f"{sample_dt.isoformat() if pd.notna(sample_dt) else 'unknown'}|{site_code_raw or 'na'}"
        )
        comment = normalize_text(row.get("Comments"))
        comments = " | ".join(
            part for part in (f"Position: {position}" if position else None, comment) if part
        )
        base = {
            "site_name": site_name,
            "site_code_raw": site_code_raw,
            "latitude": row.get("latitude"),
            "longitude": row.get("longitude"),
            "watershed": "Libbing / ONC",
            "sample_datetime": sample_dt,
            "sample_label": site_code_raw,
            "sample_key": sample_key,
            "comments": comments or None,
            "samplers": normalize_text(row.get("Sampled By")),
            "ph": row.get("pH"),
            "temperature_c": row.get("Temp (degC)"),
            "conductivity_us": row.get("Conductivity"),
            "tds_mgl": row.get("TDS"),
            "alkalinity_meq": row.get("Alkalinity (meq)"),
            "total_coliform_mpn": _first_col(row, "Total Coliform"),
            "ecoli_mpn": _first_col(row, "E. coli"),
            "lab_name": "Libbing Field/Lab",
            "date_submitted": sample_dt,
            "date_results_received": sample_dt,
            "report_reference": "libbing-charge-balance",
            "detection_limit_lower": None,
            "detection_limit_upper": None,
            "method": None,
        }

        has_lab = False
        for col, unit in {**ANALYTES, **DERIVED}.items():
            if col not in df.columns:
                continue
            if append_result(
                canonical_rows,
                base,
                analyte=_analyte_name(col),
                value=coerce_numeric(row.get(col)),
                unit=unit,
            ):
                has_lab = True
        if not has_lab:
            append_blank(canonical_rows, base)

    return to_canonical_frame(canonical_rows)
