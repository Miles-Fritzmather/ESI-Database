"""Mirasol Springs Master Spreadsheet.xlsx, sheet "Water Samples" -> canonical rows.

The sheet is renamed onto the urban-master layout (``_MIRASOL_TO_URBAN``) and then
melted by ``master_extractor.urban_master_dataframe_to_canonical``. Columns absent
from that map are not scraped. Urban columns Mirasol doesn't have stay empty.

Special cases
-------------
- Only rows with ``QC == "Sample"`` are kept.
- Collection dates on or after 2025-10-01 are dropped.
- A leading ``MS `` on the site code is stripped. A trailing ``rep`` is kept.
  ``Farm Well`` / ``Farm well`` collapse to ``Farm Well``.
- ``_ANONYMIZED_SITES`` replaces private-well code, name, coordinates, comments,
  and samplers before anything else can see them.
- ``_SITE_NAMES`` is the display name. The sub-basin (Roy Creek North, …) is
  passed through as the watershed and folded to Hill Country by
  ``site_registry.normalize_watershed``.
- Those codes are not in the SiteNames registry, so :func:`seed_mirasol_sites`
  inserts them before injection and the rows resolve by code.
- ``Site Code`` is copied into ``map_number``, which the urban converter reads
  as ``site_code_raw``.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

import pandas as pd  # type: ignore

from .master_extractor import URBAN_MASTER_COLUMN_NAMES, urban_master_dataframe_to_canonical


MIRASOL_FILENAME = "Mirasol Springs Master Spreadsheet.xlsx"
MIRASOL_WATERSHED = "Hill Country"


def _strip_columns(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out.columns = [str(c).strip() for c in out.columns]
    return out


# Wells on private land whose owner asked that the data stay anonymous. Their workbook codes
# are public state well numbers, so code, name AND coordinates are all replaced before
# anything downstream (sites, sample keys, aliases) can see them.
_ANONYMIZED_SITES: dict[str, tuple[str, str]] = {
    "5748602": ("PW-1", "Private Well 1"),
    "5748908": ("PW-2", "Private Well 2"),
    "5748913": ("PW-3", "Private Well 3"),
}

# Codes after the retired "MS " (Mirasol Springs) prefix is stripped -> display name that
# spells out the sub-basin, since the watershed column only says "Hill Country".
_SITE_NAMES: dict[str, str] = {
    "EC CP": "Elder Creek Convergence Pool",
    "EC CS": "Elder Creek Convergence Stream",
    "EC Head": "Elder Creek Head",
    "EC S1": "Elder Creek Spring 1",
    "EC S2": "Elder Creek Spring 2",
    "RCN Bath": "Roy Creek North Bath",
    "RCN W1": "Roy Creek North Water 1",
    "RCN W3": "Roy Creek North Water 3",
    "RCN CS1": "Roy Creek North Comma Springs 1",
    "RCN CS2": "Roy Creek North Comma Springs 2",
    "RCS LDS": "Roy Creek South Little Deadmans Spring",
    "RCS Top": "Roy Creek South Top",
    "RCS TB": "Roy Creek South Trail Bridge",
    "RCS Resurgence 1": "Roy Creek South Resurgence 1",
    "RCS Road": "Roy Creek South Road",
    "DHP": "Deadmans Hole Pool",
    "DHSU": "Deadmans Hole Stream Upper",
    "DHSL": "Deadmans Hole Stream Lower",
    "Ped LT": "Pedernales La Tierra",
    "PLT": "Pedernales La Tierra",
    "Ped Ham": "Pedernales Hammetts Crossing",
    "PS": "Pig Spring",
    "Farm Well": "Farm Well",
}

_REP_RE = re.compile(r"\s+rep$", re.IGNORECASE)
_MS_PREFIX_RE = re.compile(r"^MS\s+")


def _recode(raw_code) -> tuple[str, str | None, bool] | None:
    """``(code, name override or None, anonymize)`` for a raw ``Site Code``, or ``None``."""
    code = _clean_cell(raw_code)
    if not code or code.lower() == "nan":
        return None
    base = _REP_RE.sub("", code)
    rep = " Rep" if base != code else ""
    base = _MS_PREFIX_RE.sub("", base)
    if base in _ANONYMIZED_SITES:
        new_code, name = _ANONYMIZED_SITES[base]
        return new_code + rep, name, True
    # The workbook spells one site both "Farm Well" and "Farm well"; key names case-blind.
    for known, name in _SITE_NAMES.items():
        if base.lower() == known.lower():
            return known + rep, name, False
    return base + rep, None, False


def _apply_site_overrides(df: pd.DataFrame) -> pd.DataFrame:
    """Strip the "MS " prefix, apply full site names, and anonymize private wells.

    Works on the raw workbook columns so every reader of the sheet sees the same identities.
    """
    out = df.copy()
    for idx, raw in out["Site Code"].items():
        recoded = _recode(raw)
        if recoded is None:
            continue
        code, name, anonymize = recoded
        out.at[idx, "Site Code"] = code
        if name is not None:
            out.at[idx, "Site Name"] = name
        if anonymize:
            for col in ("Latitude", "Longitude", "Comments", "Samplers"):
                if col in out.columns:
                    out.at[idx, col] = None
    return out


# Excel header -> urban-master column. Units and lab pairing are the urban map
# (master_extractor._master_analyte_specs), not repeated here.
_MIRASOL_TO_URBAN: dict[str, str] = {
    # identity / visit / field
    "Watershed": "watershed",
    "Site Name": "sample_name",
    "Site Code": "sample_id_2020",  # also copied to map_number -> site_code_raw
    "Collection Date": "collection_datetime",
    "Latitude": "latitude",
    "Longitude": "longitude",
    "QC": "qc",
    "Conductivity (uS/cm)": "conductivity_us",
    "pH": "ph",
    "Temp (deg C)": "temp_deg_c",
    "Comments": "comments",
    "Samplers": "samplers",
    # major ions, labs, charge balance, Sr isotope
    "Sr (ppm)": "sr_mgl",
    "Ca (ppm)": "ca_mgl",
    "Mg (ppm)": "mg_mgl",
    "Na (ppm)": "na_mgl",
    "K (ppm)": "k_mgl",
    "Cation Analysis Date": "cation_analysis_date",
    "Lab": "cation_lab",
    "HCO3 (ppm)": "hco3_mgl",
    "SO4 (ppm)": "so4_mgl",
    "Cl (ppm)": "cl_mgl",
    "NO3 (ppm)": "no3_mgl",
    "F (ppm)": "f_mgl",
    "Anion Analysis Date": "anion_analysis_date",
    "Lab anions": "anion_lab",
    "Lab alkalinity": "hco3_lab",
    "Charge balance (%)": "charge_balance_pct",
    "87Sr/86Sr": "sr87_sr86",
    "2σ": "sr_2sigma",
    "Avg. Sr Standard Value": "sr_standard_value",
    "Sr Standard Name": "sr_standard_name",
    "Br (ppm)": "br_ppm",
    "NO2 (ppm)": "no2_ppm",
    "PO4 (ppm)": "po4_ppm",
    # trace elements
    "Li (ppb)": "li_ppb",
    "B (ppb)": "b_ppb",
    "Al (ppb)": "al_ppb",
    "Si (ppb)": "si_ppb",
    "P (ppb)": "p_ppb",
    "Ti (ppb)": "ti_ppb",
    "V (ppb)": "v_ppb",
    "Cr (ppb)": "cr_ppb",
    "Mn (ppb)": "mn_ppb",
    "Fe (ppb)": "fe_ppb",
    "Co (ppb)": "co_ppb",
    "Ni (ppb)": "ni_ppb",
    "Cu (ppb)": "cu_ppb",
    "Zn (ppb)": "zn_ppb",
    "As (ppb)": "as_ppb",
    "Se (ppb)": "se_ppb",
    "Rb (ppb)": "rb_ppb",
    "Zr (ppb)": "zr_ppb",
    "Mo (ppb)": "mo_ppb",
    "Ag (ppb)": "ag_ppb",
    "Cd (ppb)": "cd_ppb",
    "Sn (ppb)": "sn_ppb",
    "Sb (ppb)": "sb_ppb",
    "Cs (ppb)": "cs_ppb",
    "Ba (ppb)": "ba_ppb",
    "Tl (ppb)": "tl_ppb",
    "Pb (ppb)": "pb_ppb",
    "Bi (ppb)": "bi_ppb",
    "Th (ppb)": "th_ppb",
    "U (ppb)": "u_ppb",
}


def _mirasol_as_urban_master(xlsx_path: str) -> pd.DataFrame:
    df = _strip_columns(pd.read_excel(xlsx_path, sheet_name="Water Samples", header=0))
    qc = df["QC"].astype(str).str.strip()
    df = _apply_site_overrides(df[qc.eq("Sample")])
    df = df.rename(columns={k: v for k, v in _MIRASOL_TO_URBAN.items() if k in df.columns})
    for col in URBAN_MASTER_COLUMN_NAMES:
        if col not in df.columns:
            df[col] = None
    # Carry the Site Code through as the authoritative code (col D map_number is what the
    # canonical converter reads into ``site_code_raw``).
    df["map_number"] = df["sample_id_2020"]
    # Mirasol records a finer sub-basin per sample ("Roy Creek North", "Elder Creek", ...).
    # Pass it through so normalize_watershed folds it onto Hill Country, and fall back to the
    # parent name for the rows that leave it blank or "-".
    _ws = df["watershed"].astype(str).str.strip()
    df["watershed"] = _ws.where(~_ws.isin(["", "-", "nan", "None", "NaN"]), MIRASOL_WATERSHED)
    df["data_source"] = "mirasol-water-samples"
    df["collection_datetime"] = pd.to_datetime(df["collection_datetime"], errors="coerce")
    df["cation_analysis_date"] = pd.to_datetime(df["cation_analysis_date"], errors="coerce")
    df["anion_analysis_date"] = pd.to_datetime(df["anion_analysis_date"], errors="coerce")
    # Exclude October 2025 and later collection dates from this workbook.
    cutoff = pd.Timestamp("2025-10-01")
    df = df[df["collection_datetime"].isna() | (df["collection_datetime"] < cutoff)].copy()
    return df[URBAN_MASTER_COLUMN_NAMES]


def parse_water_samples(xlsx_path: str) -> pd.DataFrame:
    urban = _mirasol_as_urban_master(xlsx_path)
    return urban_master_dataframe_to_canonical(urban, "mirasol", "mirasol-water-samples")


def _clean_cell(value) -> str | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    s = str(value).strip()
    return s or None


def _float_cell(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _mirasol_site_records(xlsx_path: str) -> list[tuple[str, str, float | None, float | None]]:
    """One ``(site_code, site_name, lat, lon)`` per distinct ``Site Code``.

    Codes are kept as :func:`_apply_site_overrides` leaves them (including number-only ones
    like ``5747602`` and replicate labels like ``5747602 Rep``). Coordinates/name are taken
    from the first row that supplies them for each code. ``Site Name`` is always the display name - a name
    shared by a well and its replicate is still the well's name, not a classification.
    Duplicate ``(name, lat, lon)`` rows are disambiguated with the code at insert time.
    """
    df = _strip_columns(pd.read_excel(xlsx_path, sheet_name="Water Samples", header=0))
    df = _apply_site_overrides(df[df["QC"].astype(str).str.strip().eq("Sample")])
    records: dict[str, dict] = {}
    for _, row in df.iterrows():
        code = _clean_cell(row.get("Site Code"))
        if not code or code.lower() == "nan":
            continue
        rec = records.setdefault(code, {"name": None, "lat": None, "lon": None})
        if rec["name"] is None:
            rec["name"] = _clean_cell(row.get("Site Name"))
        if rec["lat"] is None:
            rec["lat"] = _float_cell(row.get("Latitude"))
        if rec["lon"] is None:
            rec["lon"] = _float_cell(row.get("Longitude"))
    return [(code, rec["name"] or code, rec["lat"], rec["lon"]) for code, rec in records.items()]


def seed_mirasol_sites(conn: sqlite3.Connection, input_dir) -> dict[str, int]:
    """Seed each Mirasol ``Site Code`` as a canonical hill-country site before injection.

    These codes are not in the SiteNames registry, so they are inserted directly as resolved
    (``unresolved = 0``) sites. Mirasol's canonical rows then resolve onto them by code.
    """
    path = Path(input_dir) / MIRASOL_FILENAME
    if not path.exists():
        return {"sites_added": 0}
    c = conn.cursor()
    added = 0
    for code, name, lat, lon in _mirasol_site_records(str(path)):
        if c.execute("SELECT site_id FROM sites WHERE site_code = ?", (code,)).fetchone():
            continue
        try:
            c.execute(
                "INSERT INTO sites (site_code, site_name, latitude, longitude, watershed, unresolved) "
                "VALUES (?, ?, ?, ?, ?, 0)",
                (code, name, lat, lon, MIRASOL_WATERSHED),
            )
        except sqlite3.IntegrityError:
            # (site_name, lat, lon) collides with an existing site; disambiguate by code.
            c.execute(
                "INSERT INTO sites (site_code, site_name, latitude, longitude, watershed, unresolved) "
                "VALUES (?, ?, ?, ?, ?, 0)",
                (code, f"{name} ({code})", lat, lon, MIRASOL_WATERSHED),
            )
        added += 1
    conn.commit()
    print(f"  [mirasol] seeded {added} hill-country sites")
    return {"sites_added": added}
