#!/usr/bin/env python3.13
"""Build the Walnut Creek data table and report.

Creates a flat `walnut_creek_data` table in the watersheds database holding every
field and lab measurement for the sites the database associates with Walnut Creek:

  - WCWWTP-1  Walnut Creek Waste Treatment Plant - raw influent sewage
  - (unnamed) Walnut Creek Waste Treatment Plant - before chlorination
  - (unnamed) Walnut Creek Waste Treatment Plant - during chlorination
  - MW-8      Austin Tap Water from Residence 8 (watershed tagged 'Walnut')

Sites merely mentioning "Walnut Bend Sink" (Onion Creek) or the "Walnut Fm."
rock formation are intentionally excluded.

Both a plain-text report and this table are rebuilt every run so the outputs stay
in sync with the source database.
"""
import sys
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib" / "python3.13" / "site-packages"))

from extractors.watersheds import FILE_MAP  # noqa: E402

DB = ROOT / "outputs" / "watersheds" / "watersheds.db"
REPORT = ROOT / "outputs" / "watersheds" / "walnut_creek_report.txt"

# Sites the database associates with Walnut Creek (see module docstring).
WALNUT_SITE_IDS = (253, 261, 458, 459)

# Every sample carries a sample_key tagged with the extractor that produced it,
# e.g. "christian_supp|...". That tag maps to the source Excel spreadsheet the
# entry was scraped from. Most tags are the extractor key with '-' -> '_', but a
# couple use a shorter alias, handled explicitly here.
_KEY_TO_FILE = {key: filename for filename, key in FILE_MAP.items()}
_PREFIX_ALIASES = {"boggy": "boggy-creek", "waller": "waller-results"}


def source_file_for(sample_key: str):
    """Return the source Excel filename a sample was scraped from, or None."""
    prefix = (sample_key or "").split("|")[0]
    if not prefix:
        return None
    key = _PREFIX_ALIASES.get(prefix, prefix.replace("_", "-"))
    return _KEY_TO_FILE.get(key, prefix)

# Human-readable units for the fixed field_results columns.
FIELD_COLUMNS = [
    ("ph", "ph", "pH units"),
    ("temperature_c", "temperature", "°C"),
    ("conductivity_us", "conductivity", "µS/cm"),
    ("tds_mgl", "tds", "mg/L"),
    ("alkalinity_meq", "alkalinity", "mEq/L"),
    ("total_coliform_mpn", "total_coliform", "MPN/100mL"),
    ("ecoli_mpn", "ecoli", "MPN/100mL"),
]


def build_table(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    cur.execute("DROP TABLE IF EXISTS walnut_creek_data")
    cur.execute(
        """
        CREATE TABLE walnut_creek_data (
            row_id                INTEGER PRIMARY KEY AUTOINCREMENT,
            site_id               INTEGER,
            site_code             TEXT,
            site_name             TEXT,
            latitude              REAL,
            longitude             REAL,
            watershed             TEXT,
            site_notes            TEXT,
            sample_id             INTEGER,
            sample_datetime       TEXT,
            sample_label          TEXT,
            sample_comments       TEXT,
            source_file           TEXT,     -- source Excel spreadsheet the entry was scraped from
            source                TEXT,     -- 'field' or 'lab'
            lab_name              TEXT,     -- lab rows only
            analyte               TEXT,
            value                 TEXT,
            unit                  TEXT,
            method                TEXT,
            detection_limit_lower REAL,
            detection_limit_upper REAL
        )
        """
    )

    placeholders = ",".join("?" for _ in WALNUT_SITE_IDS)

    # --- Field measurements: pivot fixed columns into long form -----------------
    field_select = ", ".join(col for col, _, _ in FIELD_COLUMNS)
    field_rows = cur.execute(
        f"""
        SELECT s.site_id, s.site_code, s.site_name, s.latitude, s.longitude,
               s.watershed, s.notes,
               sa.sample_id, sa.sample_datetime, sa.sample_label, sa.comments,
               sa.sample_key,
               {field_select}
        FROM samples sa
        JOIN sites s ON sa.site_id = s.site_id
        JOIN field_results fr ON fr.sample_id = sa.sample_id
        WHERE sa.site_id IN ({placeholders})
        """,
        WALNUT_SITE_IDS,
    ).fetchall()

    inserts = []
    for row in field_rows:
        base = row[:11]
        src_file = source_file_for(row[11])
        field_vals = row[12:]
        for (col, analyte, unit), val in zip(FIELD_COLUMNS, field_vals):
            if val is None:
                continue
            inserts.append(
                (*base, src_file, "field", None, analyte, str(val), unit, None, None, None)
            )

    # --- Lab measurements -------------------------------------------------------
    lab_rows = cur.execute(
        f"""
        SELECT s.site_id, s.site_code, s.site_name, s.latitude, s.longitude,
               s.watershed, s.notes,
               sa.sample_id, sa.sample_datetime, sa.sample_label, sa.comments,
               sa.sample_key,
               lb.lab_name, lr.analyte, lr.value, lr.unit, lr.method,
               lr.detection_limit_lower, lr.detection_limit_upper
        FROM samples sa
        JOIN sites s ON sa.site_id = s.site_id
        JOIN lab_submissions ls ON ls.sample_id = sa.sample_id
        JOIN lab_results lr ON lr.lab_submission_id = ls.lab_submission_id
        LEFT JOIN labs lb ON ls.lab_id = lb.lab_id
        WHERE sa.site_id IN ({placeholders})
        """,
        WALNUT_SITE_IDS,
    ).fetchall()

    for row in lab_rows:
        base = row[:11]
        src_file = source_file_for(row[11])
        lab_name, analyte, value, unit, method, dll, dlu = row[12:]
        inserts.append(
            (
                *base, src_file, "lab", lab_name, analyte,
                None if value is None else str(value),
                unit, method, dll, dlu,
            )
        )

    cur.executemany(
        """
        INSERT INTO walnut_creek_data (
            site_id, site_code, site_name, latitude, longitude, watershed,
            site_notes, sample_id, sample_datetime, sample_label, sample_comments,
            source_file, source, lab_name, analyte, value, unit, method,
            detection_limit_lower, detection_limit_upper
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        inserts,
    )
    conn.commit()
    return len(field_rows), len(inserts)


def build_report(conn: sqlite3.Connection) -> None:
    cur = conn.cursor()
    lines = []
    w = lines.append

    w("=" * 78)
    w("WALNUT CREEK WATER-QUALITY DATA REPORT")
    w("=" * 78)
    w("")
    w("Source: watersheds.db  (data built transiently; no table persisted)")
    w("Scope:  Walnut Creek Waste Treatment Plant sites + MW-8 (watershed='Walnut')")
    w("")

    total = cur.execute("SELECT COUNT(*) FROM walnut_creek_data").fetchone()[0]
    n_field = cur.execute(
        "SELECT COUNT(*) FROM walnut_creek_data WHERE source='field'"
    ).fetchone()[0]
    n_lab = cur.execute(
        "SELECT COUNT(*) FROM walnut_creek_data WHERE source='lab'"
    ).fetchone()[0]
    n_samples = cur.execute(
        "SELECT COUNT(DISTINCT sample_id) FROM walnut_creek_data"
    ).fetchone()[0]
    n_analytes = cur.execute(
        "SELECT COUNT(DISTINCT analyte) FROM walnut_creek_data"
    ).fetchone()[0]

    w("SUMMARY")
    w("-" * 78)
    w(f"  Total measurements : {total}")
    w(f"    field results    : {n_field}")
    w(f"    lab results      : {n_lab}")
    w(f"  Distinct samples   : {n_samples}")
    w(f"  Distinct analytes  : {n_analytes}")
    w("")

    w("SOURCE SPREADSHEETS")
    w("-" * 78)
    src_rows = cur.execute(
        """
        SELECT COALESCE(source_file, '(unknown)') AS src,
               COUNT(DISTINCT sample_id) AS n_samples, COUNT(*) AS n_meas
        FROM walnut_creek_data
        GROUP BY src
        ORDER BY n_meas DESC
        """
    ).fetchall()
    for src, ns, nm in src_rows:
        w(f"  {src}")
        w(f"    samples={ns}   measurements={nm}")
    w("")

    w("SITES")
    w("-" * 78)
    site_rows = cur.execute(
        """
        SELECT site_code, site_name, latitude, longitude, watershed,
               COUNT(DISTINCT sample_id) AS n_samples, COUNT(*) AS n_meas
        FROM walnut_creek_data
        GROUP BY site_id
        ORDER BY n_meas DESC
        """
    ).fetchall()
    for code, name, lat, lon, ws, ns, nm in site_rows:
        code = code or "(no code)"
        coord = f"{lat:.5f}, {lon:.5f}" if lat is not None and lon is not None else "no coords"
        w(f"  {code:<12} {name}")
        w(f"    watershed={ws or 'n/a':<22} coords=({coord})")
        w(f"    samples={ns}   measurements={nm}")
        w("")

    w("SAMPLING DATES")
    w("-" * 78)
    date_rows = cur.execute(
        """
        SELECT site_code, sample_datetime, sample_label, COUNT(*)
        FROM walnut_creek_data
        GROUP BY sample_id
        ORDER BY sample_datetime, site_code
        """
    ).fetchall()
    for code, dt, label, n in date_rows:
        code = code or "(no code)"
        dt = (dt or "unknown")[:10]
        w(f"  {dt:<12} {code:<12} {label or '':<18} {n} measurements")
    w("")

    w("TOP ANALYTES (by measurement count)")
    w("-" * 78)
    analyte_rows = cur.execute(
        """
        SELECT analyte, unit, COUNT(*) AS n
        FROM walnut_creek_data
        GROUP BY analyte, unit
        ORDER BY n DESC, analyte
        LIMIT 40
        """
    ).fetchall()
    for analyte, unit, n in analyte_rows:
        w(f"  {analyte:<40} {unit or '':<12} {n}")
    w("")

    w("FIELD MEASUREMENTS (all)")
    w("-" * 78)
    field_rows = cur.execute(
        """
        SELECT site_code, sample_datetime, analyte, value, unit
        FROM walnut_creek_data
        WHERE source='field'
        ORDER BY site_code, sample_datetime, analyte
        """
    ).fetchall()
    if field_rows:
        for code, dt, analyte, value, unit in field_rows:
            code = code or "(no code)"
            dt = (dt or "unknown")[:10]
            w(f"  {code:<12} {dt:<12} {analyte:<16} {value} {unit or ''}")
    else:
        w("  (none)")
    w("")

    w("IN-SCOPE SAMPLES WITH NO MEASUREMENT DATA")
    w("-" * 78)
    placeholders = ",".join("?" for _ in WALNUT_SITE_IDS)
    empty_rows = cur.execute(
        f"""
        SELECT s.site_code, s.site_name, sa.sample_datetime, sa.sample_label, sa.comments
        FROM samples sa
        JOIN sites s ON sa.site_id = s.site_id
        WHERE sa.site_id IN ({placeholders})
          AND sa.sample_id NOT IN (SELECT DISTINCT sample_id FROM walnut_creek_data)
        ORDER BY s.site_name, sa.sample_datetime
        """,
        WALNUT_SITE_IDS,
    ).fetchall()
    if empty_rows:
        for code, name, dt, label, comments in empty_rows:
            w(f"  {name}")
            w(f"    date={(dt or 'unknown')[:10]}  label={label or 'n/a'}")
            w(f"    note={comments or ''}")
            w("")
    else:
        w("  (none)")
        w("")

    w("=" * 78)
    w("END OF REPORT")
    w("=" * 78)

    REPORT.write_text("\n".join(lines) + "\n")


def main() -> None:
    conn = sqlite3.connect(DB)
    try:
        n_field_samples, total = build_table(conn)
        build_report(conn)
    finally:
        # The long table is a transient scratch table; never leave it in the DB.
        conn.execute("DROP TABLE IF EXISTS walnut_creek_data")
        conn.commit()
        conn.close()
    print(f"Built {total} rows from {n_field_samples} field samples + lab results (scratch table dropped)")
    print(f"Report written to: {REPORT}")


if __name__ == "__main__":
    main()
