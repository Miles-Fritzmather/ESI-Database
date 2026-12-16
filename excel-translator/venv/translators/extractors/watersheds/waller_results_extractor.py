"""Results_Water quality_Waller.xlsx, sheet "All" -> canonical rows.

Header is row 1. The table does not end at the last filled cell: the last
sample row is the one whose column-A cell has a double bottom border
(:func:`_last_table_row`). Rows below that border are ignored.

Special cases
-------------
- ``Site ID`` (``WAC-1``, …) is ``site_code_raw`` and ``sample_label``.
  ``site_name`` prefers ``Sample Names for Plots``, then Site ID.
- Latitude and longitude are degrees-minutes-seconds. Longitude is forced
  negative (the sheet records an unsigned westing).
- ``HCO3 (meq/L)`` is both ``field_results.alkalinity_meq`` and a melted analyte.
- ``Bicarbonate (mg/L)`` is stored as ``bicarbonate_mgl``, not the header slug
  ``bicarbonate_mg_l``.
- Other chemistry headers are slugged (``Li (ppb)`` -> ``li_ppb``).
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

SHEET = "All"

# Excel header -> (stored analyte, unit). None analyte means "slug the header".
ANALYTES: dict[str, tuple[str | None, str]] = {
    "Li (ppb)": (None, "ppb"),
    "B (ppb)": (None, "ppb"),
    "Na (ppm)": (None, "mg/L"),
    "Mg (ppm)": (None, "mg/L"),
    "Al (ppb)": (None, "ppb"),
    "Si (ppm)": (None, "mg/L"),
    "P (ppb)": (None, "ppb"),
    "K (ppm)": (None, "mg/L"),
    "Ca (ppm)": (None, "mg/L"),
    "Mn (ppb)": (None, "ppb"),
    "Fe (ppb)": (None, "ppb"),
    "Ni (ppb)": (None, "ppb"),
    "Cu (ppb)": (None, "ppb"),
    "Zn (ppb)": (None, "ppb"),
    "As (ppb)": (None, "ppb"),
    "Sr (ppb)": (None, "ppb"),
    "F (ppm)": (None, "mg/L"),
    "Cl (ppm)": (None, "mg/L"),
    "NO2 (ppm)": (None, "mg/L"),
    "Br (ppm)": (None, "mg/L"),
    "NO3 (ppm)": (None, "mg/L"),
    "SO4 (ppm)": (None, "mg/L"),
    "PO4 (ppm)": (None, "mg/L"),
    "87Sr/86Sr": (None, "ratio"),
    "Charge balance (%)": (None, "%"),
    "Ca (meq/L)": (None, "mEq/L"),
    "Mg (meq/L)": (None, "mEq/L"),
    "Na (meq/L)": (None, "mEq/L"),
    "K (meq/L)": (None, "mEq/L"),
    "Cl (meq/L)": (None, "mEq/L"),
    "SO4 (meq/L)": (None, "mEq/L"),
    "HCO3 (meq/L)": (None, "mEq/L"),  # also copied to field_results.alkalinity_meq
    "Bicarbonate (mg/L)": ("bicarbonate_mgl", "mg/L"),
}

def _dms_to_decimal(value, *, west_longitude: bool = False) -> float | None:
    if pd.isna(value):
        return None
    s = str(value).strip()
    m = re.match(r"(\d+)°(\d+)'([\d.]+)", s)
    if m:
        deg = float(m.group(1)) + float(m.group(2)) / 60.0 + float(m.group(3)) / 3600.0
        if west_longitude:
            deg = -deg
        return deg
    try:
        return float(s.replace(",", ""))
    except ValueError:
        return None


def _last_table_row(xlsx_path: str, sheet_name: str = SHEET) -> int:
    """1-based Excel row of the last sample (double bottom border on column A)."""
    from openpyxl import load_workbook

    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    try:
        ws = wb[sheet_name]
        for row in ws.iter_rows(min_row=2, max_col=1):
            cell = row[0]
            bottom = cell.border.bottom.style if cell.border and cell.border.bottom else None
            if bottom == "double":
                return cell.row
        raise ValueError(f"No table end border found on sheet {sheet_name!r} in {xlsx_path}")
    finally:
        wb.close()


def _load_all_sheet(xlsx_path: str) -> pd.DataFrame:
    last_row = _last_table_row(xlsx_path)
    df = pd.read_excel(xlsx_path, sheet_name=SHEET, header=0, nrows=last_row - 1)
    df.columns = [str(c).strip() for c in df.columns]
    df = df[df["Site ID"].notna()].copy()
    sid = df["Site ID"].astype(str).str.strip()
    df = df[sid.ne("") & ~sid.str.lower().isin(["nan", "site id"])].copy()
    df["collection_date"] = pd.to_datetime(df["Collection date"], errors="coerce")
    df["latitude"] = df["Latitude"].apply(lambda v: _dms_to_decimal(v, west_longitude=False))
    df["longitude"] = df["Longitude"].apply(lambda v: _dms_to_decimal(v, west_longitude=True))
    return df.reset_index(drop=True)


def _stored_analyte(header: str, explicit: str | None) -> str:
    return explicit if explicit else slug_header(header)


def parse_all_sheet(xlsx_path: str) -> pd.DataFrame:
    df = _load_all_sheet(xlsx_path)
    canonical_rows: list[dict] = []

    for _, row in df.iterrows():
        site_id = normalize_text(row.get("Site ID")) or "unknown"
        site_name = normalize_text(row.get("Sample Names for Plots")) or site_id
        sample_dt = row.get("collection_date")
        base = {
            "site_name": site_name,
            "site_code_raw": site_id if site_id != "unknown" else None,
            "latitude": row.get("latitude"),
            "longitude": row.get("longitude"),
            "watershed": "Waller Creek",
            "sample_datetime": sample_dt,
            "sample_label": site_id,
            "sample_key": f"waller|{site_id}|{sample_dt.isoformat() if pd.notna(sample_dt) else 'unknown'}",
            "comments": normalize_text(row.get("Notes")) or normalize_text(row.get("Sample description")),
            "samplers": normalize_text(row.get("Samplers")),
            "ph": row.get("pH"),
            "temperature_c": row.get("Temperature (°C)"),
            "conductivity_us": row.get("Conductivity (µS/cm)"),
            "tds_mgl": None,
            "alkalinity_meq": row.get("HCO3 (meq/L)"),
            "total_coliform_mpn": row.get("Total Coliforms (MPN/100mL)"),
            "ecoli_mpn": row.get("E. coli (MPN/100mL)"),
            "lab_name": "Waller Results",
            "date_submitted": sample_dt,
            "date_results_received": sample_dt,
            "report_reference": "waller-results-all",
            "detection_limit_lower": None,
            "detection_limit_upper": None,
            "method": None,
        }

        has_lab = False
        for header, (explicit, unit) in ANALYTES.items():
            if header not in df.columns:
                continue
            if append_result(
                canonical_rows,
                base,
                analyte=_stored_analyte(header, explicit),
                value=coerce_numeric(row.get(header)),
                unit=unit,
            ):
                has_lab = True
        if not has_lab:
            append_blank(canonical_rows, base)

    return to_canonical_frame(canonical_rows)
