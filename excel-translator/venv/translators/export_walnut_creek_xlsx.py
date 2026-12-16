#!/usr/bin/env python3.13
"""Export Walnut Creek data to an Excel workbook, then drop the temp DB table.

Rebuilds the `walnut_creek_data` table (via build_walnut_creek_report), writes
every row to an .xlsx workbook, and finally removes the table from watersheds.db
so the database is left untouched.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib" / "python3.13" / "site-packages"))

import sqlite3
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

import build_walnut_creek_report as bwc

DB = bwc.DB
XLSX = ROOT / "outputs" / "watersheds" / "walnut_creek_data.xlsx"


def export(conn: sqlite3.Connection) -> int:
    cur = conn.cursor()
    cols = [
        "site_id", "site_code", "site_name", "latitude", "longitude", "watershed",
        "site_notes", "sample_id", "sample_datetime", "sample_label",
        "sample_comments", "source_file", "source", "lab_name", "analyte", "value",
        "unit", "method", "detection_limit_lower", "detection_limit_upper",
    ]
    rows = cur.execute(
        f"SELECT {', '.join(cols)} FROM walnut_creek_data "
        "ORDER BY site_code, sample_datetime, source, analyte"
    ).fetchall()

    wb = Workbook()
    ws = wb.active
    ws.title = "Walnut Creek Data"

    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="1F6F54")
    ws.append([c.replace("_", " ").title() for c in cols])
    for cell in ws[1]:
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.freeze_panes = "A2"

    for r in rows:
        ws.append(list(r))

    # Column widths sized to contents (capped).
    for i, col in enumerate(cols, start=1):
        longest = max([len(col)] + [len(str(r[i - 1])) for r in rows] or [0])
        ws.column_dimensions[get_column_letter(i)].width = min(longest + 2, 55)

    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{len(rows) + 1}"

    XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(XLSX)
    return len(rows)


def main() -> None:
    # Ensure the table is fresh before exporting.
    conn = sqlite3.connect(DB)
    bwc.build_table(conn)

    n = export(conn)

    # Remove the temporary table from the database.
    conn.execute("DROP TABLE IF EXISTS walnut_creek_data")
    conn.commit()
    conn.close()

    print(f"Wrote {n} rows to {XLSX}")
    print("Dropped walnut_creek_data table from watersheds.db")


if __name__ == "__main__":
    main()
