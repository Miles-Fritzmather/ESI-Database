"""REU 2024 workbook (REU2024_DataSummary_HSclean.xlsx), sheet "Joslyn".

Header is row 1. The Lucy sheet has the same headers and is parsed by
:func:`_sheet_to_canonical` — see ``lucy_extractor`` for the field-ID to
``BOG-*`` code map. This Joslyn sheet is not injected (``EXCLUDED_KEYS``);
site identities for ONCK / BLCK / WAL are still unsettled, so ``site_code_raw``
is left empty.

Excel header -> where it goes
-----------------------------
    Site                  site_name
    Lat / Long            latitude / longitude
    Collection Date       sample_datetime and date_submitted
    Cation Analysis Date  date_results_received (fallback: Anion Analysis Date)
    Sampled By            samplers, sample_label, and lab_results.method
    Notes / Notes:        comments
    pH, T (°C), Conductivity (uS/cm), TDS (ppm)
                          field_results

``ANALYTES`` and ``DERIVED`` are melted; the stored name is a slug of the header.

Watershed is not a column. It is guessed from the site name
(:func:`_watershed_from_site`):

    BOG-*, or a leading BC / AC / C token     Boggy Creek
    WAL-*                                     Waller Creek
    ONCK-*                                    Onion Creek
    BLCK-*                                    Blackland Creek
    anything else                             REU 2024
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

# Excel header -> unit.
ANALYTES: dict[str, str] = {
    "Li (ppb)": "ppb",
    "B (ppb)": "ppb",
    "Na (ppm)": "mg/L",
    "Mg (ppm)": "mg/L",
    "Al (ppb)": "ppb",
    "Si (ppm)": "mg/L",
    "P (ppb)": "ppb",
    "K (ppm)": "mg/L",
    "Ca (ppm)": "mg/L",
    "Mn (ppb)": "ppb",
    "Fe (ppb)": "ppb",
    "Ni (ppb)": "ppb",
    "Cu (ppb)": "ppb",
    "Zn (ppb)": "ppb",
    "As (ppb)": "ppb",
    "Sr (ppb)": "ppb",
    "Fluoride (ppm)": "mg/L",
    "Chloride (ppm)": "mg/L",
    "Nitrite (ppm)": "mg/L",
    "Bromide (ppm)": "mg/L",
    "Nitrate (ppm)": "mg/L",
    "Sulfate (ppm)": "mg/L",
    "Phosphate (ppm)": "mg/L",
    "Bicarbonate (mg/L)": "mg/L",
}

DERIVED: dict[str, str] = {
    "ORP (uv)": "mV",
    "Sr/Ca": "ratio",
    "Sr/Mg": "ratio",
    "Charge balance (%)": "%",
}


def _watershed_from_site(site_name: str) -> str:
    s = (site_name or "").strip()
    if s.startswith("BOG-") or re.match(r"^(BC|AC|C)\b", s):
        return "Boggy Creek"
    if s.startswith("WAL-"):
        return "Waller Creek"
    if s.startswith("ONCK-"):
        return "Onion Creek"
    if s.startswith("BLCK-"):
        return "Blackland Creek"
    return "REU 2024"


def _load_sheet(xlsx_path: str, sheet_name: str) -> pd.DataFrame:
    df = pd.read_excel(xlsx_path, sheet_name=sheet_name, header=0)
    df.columns = [str(c).strip() for c in df.columns]
    df = df[df["Site"].notna()].copy()
    site = df["Site"].astype(str).str.strip()
    df = df[site.ne("") & ~site.str.lower().eq("site")].copy()
    df["collection_date"] = pd.to_datetime(df["Collection Date"], errors="coerce")
    df["cation_analysis_date"] = pd.to_datetime(df["Cation Analysis Date"], errors="coerce")
    df["anion_analysis_date"] = pd.to_datetime(df["Anion Analysis Date"], errors="coerce")
    df["latitude"] = pd.to_numeric(df["Lat"], errors="coerce")
    df["longitude"] = pd.to_numeric(df["Long"], errors="coerce")
    df["_sheet"] = sheet_name.lower()
    return df.reset_index(drop=True)


def _sheet_to_canonical(df: pd.DataFrame) -> pd.DataFrame:
    notes_col = "Notes:" if "Notes:" in df.columns else "Notes"
    canonical_rows: list[dict] = []

    for _, row in df.iterrows():
        site_name = normalize_text(row.get("Site")) or "Unknown Site"
        sample_dt = row.get("collection_date")
        sheet_tag = row.get("_sheet") or "reu"
        sample_label = normalize_text(row.get("Sampled By"))
        base = {
            "site_name": site_name,
            "latitude": row.get("latitude"),
            "longitude": row.get("longitude"),
            "watershed": _watershed_from_site(site_name),
            "sample_datetime": sample_dt,
            "sample_label": sample_label,
            "sample_key": (
                f"joslyn|{sheet_tag}|{site_name}|"
                f"{sample_dt.isoformat() if pd.notna(sample_dt) else 'unknown'}|{site_name}"
            ),
            "comments": normalize_text(row.get(notes_col)),
            "samplers": sample_label,
            "ph": row.get("pH"),
            "temperature_c": row.get("T (°C)"),
            "conductivity_us": row.get("Conductivity (uS/cm)"),
            "tds_mgl": row.get("TDS (ppm)"),
            "alkalinity_meq": None,
            "total_coliform_mpn": None,
            "ecoli_mpn": None,
            "lab_name": "REU 2024 HS",
            "date_submitted": sample_dt,
            "date_results_received": row.get("cation_analysis_date") or row.get("anion_analysis_date"),
            "report_reference": f"reu2024-hs-{sheet_tag}",
            "detection_limit_lower": None,
            "detection_limit_upper": None,
            "method": sample_label,
        }

        has_lab = False
        for col, unit in {**ANALYTES, **DERIVED}.items():
            if col not in df.columns:
                continue
            if append_result(
                canonical_rows, base, analyte=slug_header(col), value=coerce_numeric(row.get(col)), unit=unit
            ):
                has_lab = True
        if not has_lab:
            append_blank(canonical_rows, base)

    return to_canonical_frame(canonical_rows)


def parse_reu2024_summary(xlsx_path: str) -> pd.DataFrame:
    """Parse the Joslyn sheet. Not injected; kept until those site codes are settled."""
    return _sheet_to_canonical(_load_sheet(xlsx_path, "Joslyn"))
