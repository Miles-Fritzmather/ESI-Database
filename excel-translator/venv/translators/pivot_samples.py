#!/usr/bin/env python3.13
"""Pivot measurement data into a readable sample x analyte table.

Turns the tidy long-format measurements (one row per measurement) into a wide
matrix where:

  - each ROW is a single sample (site + date + label), and
  - each COLUMN is an analyte, headed with its unit, e.g. "ca_mgl (mg/L)".

The system is dataset-agnostic: point it at any set of site_ids. It reuses the
same field+lab merge logic as build_walnut_creek_report, writes an .xlsx
workbook, and never leaves a scratch table behind in the database.

Run directly to produce the Walnut Creek workbook.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib" / "python3.13" / "site-packages"))

import re
import sqlite3
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

import build_walnut_creek_report as bwc

# Sample-identifying columns that lead each row, in display order. "Source File"
# is the source Excel spreadsheet the sample was scraped from.
META_COLUMNS = [
    ("site_code", "Site Code"),
    ("site_name", "Site Name"),
    ("source_file", "Source File"),
    ("watershed", "Watershed"),
    ("latitude", "Latitude"),
    ("longitude", "Longitude"),
    ("sample_datetime", "Sample Date"),
    ("sample_label", "Sample Label"),
    ("sample_comments", "Sample Comments"),
]

# Field analytes are surfaced first (in this order) because they are the common,
# always-interesting parameters; everything else follows alphabetically.
FIELD_ANALYTE_ORDER = [
    "ph", "temperature", "conductivity", "tds", "alkalinity",
    "total_coliform", "ecoli",
]

# Many analytes are the SAME measurement reported in redundant units (e.g. Ca as
# ca_mgl / ca_meq / ca_mmol / ca_molar are exact unit conversions of each other).
# When canonical_units is on we keep just one unit per species. Suffixes are
# listed most-preferred first; mg/L is the default because it is the most common
# reporting unit in this dataset.
CONVERSION_SUFFIXES = ["mgl", "meq", "mmol", "molar"]
_CONVERSION_RE = re.compile(r"^(?P<base>.+)_(?P<suf>" + "|".join(CONVERSION_SUFFIXES) + r")$")


def collapse_unit_conversions(analytes):
    """Drop redundant unit-conversion columns, keeping one canonical unit each.

    Only analytes whose names end in a known conversion suffix (mgl/meq/mmol/molar)
    are affected; within each chemical species the highest-preference unit present
    is kept and the rest dropped. All other analytes pass through untouched.
    """
    # Group conversion-family members by chemical base name.
    families = {}
    for a in analytes:
        m = _CONVERSION_RE.match(a)
        if m:
            families.setdefault(m.group("base"), {})[m.group("suf")] = a

    drop = set()
    for base, members in families.items():
        keep_suf = next(s for s in CONVERSION_SUFFIXES if s in members)
        for suf, name in members.items():
            if suf != keep_suf:
                drop.add(name)

    return [a for a in analytes if a not in drop], drop


def _num(value):
    """Coerce numeric strings to float so Excel treats them as numbers."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def pivot(conn: sqlite3.Connection, site_ids, canonical_units=True):
    """Return (headers, rows, n_analytes, dropped) for a wide sample x analyte table.

    Includes every in-scope sample, even ones with no measurements, so nothing
    is silently dropped. Assumes bwc.build_table has populated walnut_creek_data
    (or an equivalently shaped long table) for these sites.

    When ``canonical_units`` is True (default), redundant unit-conversion columns
    are collapsed to a single canonical unit per species (see
    :func:`collapse_unit_conversions`); pass False to keep every unit variant.
    """
    cur = conn.cursor()
    placeholders = ",".join("?" for _ in site_ids)

    # Ordered analyte columns: preferred field analytes first, then the rest A-Z.
    analyte_units = dict(
        cur.execute(
            "SELECT analyte, unit FROM walnut_creek_data GROUP BY analyte"
        ).fetchall()
    )
    present = set(analyte_units)
    ordered = [a for a in FIELD_ANALYTE_ORDER if a in present]
    ordered += sorted(present - set(ordered))

    dropped = set()
    if canonical_units:
        ordered, dropped = collapse_unit_conversions(ordered)

    def col_header(analyte):
        unit = analyte_units.get(analyte)
        return f"{analyte} ({unit})" if unit else analyte

    headers = [label for _, label in META_COLUMNS] + [col_header(a) for a in ordered]

    # One row per in-scope sample, with metadata from the samples/sites tables so
    # empty samples still appear. sample_key resolves the source spreadsheet.
    sample_rows = cur.execute(
        f"""
        SELECT sa.sample_id, s.site_code, s.site_name, sa.sample_key, s.watershed,
               s.latitude, s.longitude, sa.sample_datetime,
               sa.sample_label, sa.comments
        FROM samples sa
        JOIN sites s ON sa.site_id = s.site_id
        WHERE sa.site_id IN ({placeholders})
        ORDER BY s.site_code, sa.sample_datetime, sa.sample_id
        """,
        site_ids,
    ).fetchall()

    # Measurements keyed by (sample_id, analyte).
    values = {}
    for sid, analyte, value in cur.execute(
        "SELECT sample_id, analyte, value FROM walnut_creek_data"
    ):
        values[(sid, analyte)] = _num(value)

    rows = []
    for sr in sample_rows:
        sid = sr[0]
        # Columns: site_code, site_name, sample_key, watershed, lat, lon, date, label, comments
        source_file = bwc.source_file_for(sr[3])
        meta = [sr[1], sr[2], source_file, sr[4], sr[5], sr[6], sr[7], sr[8], sr[9]]
        if meta[6]:
            meta[6] = meta[6][:10]  # trim ISO time on the date
        analyte_cells = [values.get((sid, a)) for a in ordered]
        rows.append(meta + analyte_cells)

    return headers, rows, len(ordered), dropped


def write_xlsx(headers, rows, n_meta, out_path: Path, sheet_title: str,
               source_files=None):
    wb = Workbook()

    # Record the source spreadsheets as document metadata on the workbook itself.
    if source_files:
        props = wb.properties
        props.title = sheet_title
        props.creator = "excel-translator / pivot_samples.py"
        props.keywords = "; ".join(source_files)
        props.description = (
            "Source spreadsheets (per-sample origin also in the 'Source File' "
            "column): " + "; ".join(source_files)
        )

    ws = wb.active
    ws.title = sheet_title

    ws.append(headers)
    meta_fill = PatternFill("solid", fgColor="1F6F54")
    analyte_fill = PatternFill("solid", fgColor="2E7D8F")
    for i, cell in enumerate(ws[1], start=1):
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = meta_fill if i <= n_meta else analyte_fill
        cell.alignment = Alignment(horizontal="center", vertical="bottom", wrap_text=True)
    ws.row_dimensions[1].height = 42

    for r in rows:
        ws.append(r)

    # Freeze metadata columns and the header row.
    ws.freeze_panes = ws.cell(row=2, column=n_meta + 1).coordinate

    # Column widths: generous for metadata, compact for analyte columns.
    for i in range(1, len(headers) + 1):
        if i <= n_meta:
            longest = max([len(str(headers[i - 1]))] +
                          [len(str(r[i - 1])) for r in rows] or [0])
            ws.column_dimensions[get_column_letter(i)].width = min(longest + 2, 40)
        else:
            ws.column_dimensions[get_column_letter(i)].width = 14

    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)


def main(canonical_units=True):
    out = ROOT / "outputs" / "watersheds" / "walnut_creek_by_sample.xlsx"
    conn = sqlite3.connect(bwc.DB)
    try:
        bwc.build_table(conn)  # populate the long-format scratch table
        headers, rows, n_analytes, dropped = pivot(
            conn, bwc.WALNUT_SITE_IDS, canonical_units=canonical_units
        )
        # Distinct source spreadsheets, for workbook-level metadata.
        source_files = sorted({r[2] for r in rows if r[2]})
        write_xlsx(headers, rows, len(META_COLUMNS), out,
                   "Walnut Creek by Sample", source_files=source_files)
    finally:
        conn.execute("DROP TABLE IF EXISTS walnut_creek_data")
        conn.commit()
        conn.close()

    print(f"Wrote {len(rows)} samples x {n_analytes} analytes to {out}")
    if canonical_units:
        print(f"Canonical units ON: dropped {len(dropped)} redundant conversion columns")
    else:
        print("Canonical units OFF: all unit variants kept")
    print(f"Source spreadsheets: {', '.join(source_files)}")


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Pivot samples into a wide table.")
    ap.add_argument(
        "--all-units", action="store_true",
        help="keep every unit variant instead of collapsing to a canonical unit",
    )
    args = ap.parse_args()
    main(canonical_units=not args.all_units)
