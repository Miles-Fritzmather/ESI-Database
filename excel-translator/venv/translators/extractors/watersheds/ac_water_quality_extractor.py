"""Austin Community household study, Results water quality AC.xlsx, sheet "All Results".

This study is not injected into sites / samples / lab_results. Its "sites" are
household sample IDs. :func:`build_ac_side_table` writes the sheet, almost
as-is, to a standalone ``ac_water_quality`` table with no foreign keys.
:func:`parse_all_results_sheet` still melts the sheet into canonical rows for
reference; nothing in the build calls it (see ``EXCLUDED_KEYS``).

Sheet rules (both paths)
------------------------
- Header is row 1.
- ``Sample ID``, ``Type``, ``Treatment``, and ``Sampling day`` are forward-filled
  (merged cells in the sheet).
- Columns whose header starts with ``Unnamed`` are blank separators and are dropped.

Canonical melt only (:func:`parse_all_results_sheet`)
-----------------------------------------------------
``SKIP_COLUMNS`` are sample / field metadata, not analytes.
``ANALYTES`` are melted with the unit shown. Any other numeric column is also
melted, with unit ``value`` — that catch-all is how unlisted chemistry is kept.

Special cases
-------------
- No coordinates. ``site_name`` is ``"{Type} | {Sample ID}"``.
- ``sample_key`` is ``ac|{Sample ID}|{Treatment}|{flow minutes}`` (not the date).
- ``Treatment`` is stored on ``lab_results.method``.
- Alkalinity, coliform, and E. coli are copied onto the field row and also
  melted from ``ANALYTES``.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pandas as pd  # type: ignore

from .columns import (
    append_blank,
    append_result,
    coerce_numeric,
    normalize_text,
    slug_header,
    to_canonical_frame,
)

SHEET = "All Results"
AC_FILENAME = "Results water quality AC.xlsx"

# Not melted. Several of these are copied onto the field row (see the base dict).
SKIP_COLUMNS = frozenset(
    {
        "Sample ID",
        "Participants",
        "Sampling day",
        "Clear/\ndiscolored",
        "Clear/discolored",
        "Type",
        "Treatment",
        "Temperature (Hot/Cold)",
        "Water flowing time (min)",
        "Temperature (°C)",
        "pH",
        "TDS (ppm)",
        "TDS>500",
        "Conductivity (μS/cm)",
        "ln TDS",
        "Comments",
        "Unnamed: 44",
        "Cations filtration",
    }
)

# Excel header -> unit. Stored analyte is the header slug, except where noted.
ANALYTES: dict[str, str] = {
    "Alkalinity (meq)": "mEq/L",          # also field_results.alkalinity_meq
    "Bicarbonate (mg/L)": "mg/L",
    "Fluoride (ppm)": "mg/L",
    "Na (ppb)": "ppb",
    "Mg (ppb)": "ppb",
    "Al (ppb)": "ppb",
    "K (ppb)": "ppb",
    "Ca (ppb)": "ppb",
    "Mn (ppb)": "ppb",
    "Fe (ppb)": "ppb",
    "Ni (ppb)": "ppb",
    "Cu (ppb)": "ppb",
    "As (ppb)": "ppb",
    "Sr (ppb)": "ppb",
    "Pb (ppb)": "ppb",
    "F (ppm)": "mg/L",
    "Cl (ppm)": "mg/L",
    "NO2 (ppm)": "mg/L",
    "Br (ppm)": "mg/L",
    "NO3 (ppm)": "mg/L",
    "SO4 (ppm)": "mg/L",
    "PO4 (ppm)": "mg/L",
    "Charge balance (%)": "%",
    "Hardness (mg/L)": "mg/L",
    "Total coliforms (MPN/100 mL)": "MPN/100mL",  # also field_results
    "E. coli (MPN/100 mL)": "MPN/100mL",          # also field_results
    "87Sr/86Sr": "ratio",
    "87Sr/86Sr 2 sigma absolute st. error": "2σ",
    "SO4+Cl (ppm)": "mg/L",
    "Ca/Sr (ppb/pbb)": "ratio",
}


def _load_all_results(xlsx_path: str) -> pd.DataFrame:
    df = pd.read_excel(xlsx_path, sheet_name=SHEET, header=0)
    df.columns = [str(c).strip() for c in df.columns]
    for col in ("Sample ID", "Type", "Treatment", "Sampling day"):
        if col in df.columns:
            df[col] = df[col].ffill()
    df = df[df["Sample ID"].notna()].copy()
    sid = df["Sample ID"].astype(str).str.strip()
    df = df[sid.ne("") & ~sid.str.lower().eq("sample id")].copy()
    df["collection_date"] = pd.to_datetime(df["Sampling day"], errors="coerce")
    return df.reset_index(drop=True)


def parse_all_results_sheet(xlsx_path: str) -> pd.DataFrame:
    df = _load_all_results(xlsx_path)
    canonical_rows: list[dict] = []

    for _, row in df.iterrows():
        sample_id = normalize_text(row.get("Sample ID")) or "unknown"
        household = normalize_text(row.get("Type")) or "unknown"
        treatment = normalize_text(row.get("Treatment")) or "unknown"
        flow_min = coerce_numeric(row.get("Water flowing time (min)"))
        flow_tag = int(flow_min) if flow_min is not None and flow_min == flow_min else "na"
        sample_dt = row.get("collection_date")
        base = {
            "site_name": f"{household} | {sample_id}",
            "latitude": None,
            "longitude": None,
            "watershed": "Austin Community (household)",
            "sample_datetime": sample_dt,
            "sample_label": sample_id,
            "sample_key": f"ac|{sample_id}|{treatment}|{flow_tag}",
            "comments": normalize_text(row.get("Comments")),
            "ph": row.get("pH"),
            "temperature_c": row.get("Temperature (°C)"),
            "conductivity_us": row.get("Conductivity (μS/cm)"),
            "tds_mgl": row.get("TDS (ppm)"),
            "alkalinity_meq": row.get("Alkalinity (meq)"),
            "total_coliform_mpn": row.get("Total coliforms (MPN/100 mL)"),
            "ecoli_mpn": row.get("E. coli (MPN/100 mL)"),
            "lab_name": "AC Water Quality",
            "date_submitted": sample_dt,
            "date_results_received": sample_dt,
            "report_reference": "ac-all-results",
            "detection_limit_lower": None,
            "detection_limit_upper": None,
            "method": treatment,
        }

        has_lab = False
        for col, unit in ANALYTES.items():
            if col not in df.columns:
                continue
            if append_result(
                canonical_rows, base, analyte=slug_header(col), value=coerce_numeric(row.get(col)), unit=unit
            ):
                has_lab = True

        # Catch-all: numeric columns with no entry in ANALYTES or SKIP_COLUMNS.
        for col in df.columns:
            if col in SKIP_COLUMNS or col in ANALYTES or str(col).startswith("Unnamed"):
                continue
            if append_result(
                canonical_rows,
                base,
                analyte=slug_header(col),
                value=coerce_numeric(row.get(col)),
                unit="value",
            ):
                has_lab = True

        if not has_lab:
            append_blank(canonical_rows, base)

    return to_canonical_frame(canonical_rows)


def _dedup_columns(cols) -> list[str]:
    seen: dict[str, int] = {}
    out: list[str] = []
    for col in cols:
        name = re.sub(r"\s+", " ", str(col)).strip() or "column"
        if name in seen:
            seen[name] += 1
            out.append(f"{name}.{seen[name]}")
        else:
            seen[name] = 0
            out.append(name)
    return out


def build_ac_side_table(conn: sqlite3.Connection, input_dir) -> dict[str, int]:
    """Write the AC study to a standalone, flat ``ac_water_quality`` table.

    Isolated dump of "All Results" (forward-filled sample metadata, whitespace-
    normalized column names). No foreign keys. Kept so the study is not lost.
    """
    path = Path(input_dir) / AC_FILENAME
    if not path.exists():
        print(f"  [ac] {AC_FILENAME} not found; skipping standalone table")
        return {"rows": 0}
    df = _load_all_results(str(path)).copy()
    df = df.loc[:, [c for c in df.columns if not str(c).startswith("Unnamed")]]
    df.columns = _dedup_columns(df.columns)
    conn.execute("DROP TABLE IF EXISTS ac_water_quality")
    df.to_sql("ac_water_quality", conn, if_exists="replace", index=False)
    conn.commit()
    print(f"  [ac] wrote standalone ac_water_quality table ({len(df)} rows, {len(df.columns)} cols)")
    return {"rows": int(len(df))}
