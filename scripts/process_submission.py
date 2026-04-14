#!/usr/bin/env python3
"""
Process a GitHub Issue containing form submission data and add it to the SQLite database.

Usage:
    python process_submission.py --issue-body "<JSON string>" --issue-number 123

The script expects the issue body to be a JSON object with the form fields.
"""

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


DB_PATH = Path(__file__).parent.parent / "data" / "master-database.db"

MASTER_SCHEMA = """
CREATE TABLE IF NOT EXISTS watersheds (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);
"""

SITE_CLASS_SCHEMA = """
CREATE TABLE IF NOT EXISTS site_classifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);
"""

LABS_SCHEMA = """
CREATE TABLE IF NOT EXISTS labs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE NOT NULL
);
"""

SAMPLES_SCHEMA = """
CREATE TABLE IF NOT EXISTS master (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watershed_id INTEGER REFERENCES watersheds(id),
    site_classification_id INTEGER REFERENCES site_classifications(id),
    sample_name TEXT,
    map_number TEXT,
    sample_id_2020 TEXT,
    qc TEXT,
    collection_datetime TEXT,
    filtered_unfiltered TEXT,
    flow_condition TEXT,
    conductivity_us REAL,
    ph REAL,
    temp_deg_c REAL,
    charge_balance_pct REAL,
    latitude REAL,
    longitude REAL,
    samplers TEXT,
    data_source TEXT,
    comments TEXT
);
"""

ION_MGL_SCHEMA = """
CREATE TABLE IF NOT EXISTS ion_concentrations_mgl (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER REFERENCES master(id),
    cation_analysis_date TEXT,
    cation_lab_id INTEGER REFERENCES labs(id),
    anion_analysis_date TEXT,
    anion_lab_id INTEGER REFERENCES labs(id),
    hco3_lab_id INTEGER REFERENCES labs(id),
    f_lab_id INTEGER REFERENCES labs(id),
    sr REAL, ca REAL, mg REAL, na REAL, k REAL,
    so4 REAL, cl REAL, hco3 REAL, no3 REAL, f REAL
);
"""

ION_MOLAR_SCHEMA = """
CREATE TABLE IF NOT EXISTS ion_concentrations_molar (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER REFERENCES master(id),
    sr REAL, ca REAL, mg REAL, na REAL, k REAL,
    so4 REAL, cl REAL, hco3 REAL, no3 REAL, f REAL
);
"""

ION_MMOL_SCHEMA = """
CREATE TABLE IF NOT EXISTS ion_concentrations_mmol (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER REFERENCES master(id),
    sr REAL, ca REAL, mg REAL, na REAL, k REAL,
    so4 REAL, cl REAL, hco3 REAL, no3 REAL, f REAL
);
"""

ION_MEQ_SCHEMA = """
CREATE TABLE IF NOT EXISTS ion_concentrations_meq (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER REFERENCES master(id),
    sr REAL, ca REAL, mg REAL, na REAL, k REAL,
    so4 REAL, cl REAL, hco3 REAL, no3 REAL, f REAL
);
"""

ISOTOPE_SCHEMA = """
CREATE TABLE IF NOT EXISTS isotope_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER REFERENCES master(id),
    sr87_sr86 REAL,
    sr_2sigma REAL,
    sr_standard_value REAL,
    sr_standard_name TEXT
);
"""

TRACE_SCHEMA = """
CREATE TABLE IF NOT EXISTS trace_elements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sample_id INTEGER REFERENCES master(id),
    br_ppm REAL, no2_ppm REAL, po4_ppm REAL,
    li_ppb REAL, b_ppb REAL, al_ppb REAL, si_ppb REAL, p_ppb REAL,
    ti_ppb REAL, v_ppb REAL, cr_ppb REAL, mn_ppb REAL, fe_ppb REAL,
    co_ppb REAL, ni_ppb REAL, cu_ppb REAL, zn_ppb REAL, as_ppb REAL,
    se_ppb REAL, rb_ppb REAL, zr_ppb REAL, mo_ppb REAL, ag_ppb REAL,
    cd_ppb REAL, sn_ppb REAL, sb_ppb REAL, cs_ppb REAL, ba_ppb REAL,
    tl_ppb REAL, pb_ppb REAL, bi_ppb REAL, th_ppb REAL, u_ppb REAL,
    caffeine_ngl REAL, caffeine_ppm REAL
);
"""

ALL_SCHEMAS = [
    MASTER_SCHEMA, SITE_CLASS_SCHEMA, LABS_SCHEMA, SAMPLES_SCHEMA,
    ION_MGL_SCHEMA, ION_MOLAR_SCHEMA, ION_MMOL_SCHEMA, ION_MEQ_SCHEMA,
    ISOTOPE_SCHEMA, TRACE_SCHEMA,
]


def init_db(conn: sqlite3.Connection) -> None:
    """Create all tables if they don't already exist."""
    for schema in ALL_SCHEMAS:
        conn.execute(schema)
    conn.commit()


def get_or_create_lookup(conn: sqlite3.Connection, table: str, name: str) -> int | None:
    """Return the id for *name* in a lookup table, creating it if needed.

    Returns None when *name* is empty/missing.
    """
    if not name:
        return None
    row = conn.execute(f"SELECT id FROM {table} WHERE name = ?", (name,)).fetchone()
    if row:
        return row[0]
    cursor = conn.execute(f"INSERT INTO {table} (name) VALUES (?)", (name,))
    conn.commit()
    return cursor.lastrowid


def insert_sample(conn: sqlite3.Connection, data: dict, issue_number: int) -> int:
    """Insert a new sample record into the master table and return its ID."""
    watershed_id = get_or_create_lookup(conn, "watersheds", data.get("watershed", ""))
    site_class_id = get_or_create_lookup(conn, "site_classifications", data.get("site_classification", ""))

    cursor = conn.execute("""
        INSERT INTO master (
            watershed_id,
            site_classification_id,
            sample_name,
            map_number,
            sample_id_2020,
            qc,
            collection_datetime,
            filtered_unfiltered,
            flow_condition,
            conductivity_us,
            ph,
            temp_deg_c,
            charge_balance_pct,
            latitude,
            longitude,
            samplers,
            data_source,
            comments
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        watershed_id,
        site_class_id,
        data.get("sample_name", ""),
        data.get("map_number", ""),
        data.get("sample_id_2020", ""),
        data.get("qc", ""),
        data.get("collection_datetime", datetime.now(timezone.utc).isoformat()),
        data.get("filtered_unfiltered", ""),
        data.get("flow_condition", ""),
        _float_or_none(data.get("conductivity_us")),
        _float_or_none(data.get("ph")),
        _float_or_none(data.get("temp_deg_c")),
        _float_or_none(data.get("charge_balance_pct")),
        _float_or_none(data.get("latitude")),
        _float_or_none(data.get("longitude")),
        data.get("samplers", ""),
        data.get("data_source", f"github-issue-{issue_number}"),
        data.get("comments", ""),
    ))
    conn.commit()
    sample_id = int(cursor.lastrowid or 0)

    _insert_ion_mgl(conn, sample_id, data.get("ion_concentrations_mgl"))
    _insert_isotope(conn, sample_id, data.get("isotope_data"))
    _insert_trace(conn, sample_id, data.get("trace_elements"))

    return sample_id


def _float_or_none(value) -> float | None:
    """Safely convert a value to float, returning None on failure."""
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


ION_FIELDS = ["sr", "ca", "mg", "na", "k", "so4", "cl", "hco3", "no3", "f"]


def _insert_ion_mgl(conn: sqlite3.Connection, sample_id: int, ion_data: dict | None) -> None:
    if not ion_data:
        return
    conn.execute(f"""
        INSERT INTO ion_concentrations_mgl (
            sample_id, cation_analysis_date, cation_lab_id,
            anion_analysis_date, anion_lab_id, hco3_lab_id, f_lab_id,
            {', '.join(ION_FIELDS)}
        ) VALUES (?, ?, ?, ?, ?, ?, ?, {', '.join('?' for _ in ION_FIELDS)})
    """, (
        sample_id,
        ion_data.get("cation_analysis_date", ""),
        get_or_create_lookup(conn, "labs", ion_data.get("cation_lab", "")),
        ion_data.get("anion_analysis_date", ""),
        get_or_create_lookup(conn, "labs", ion_data.get("anion_lab", "")),
        get_or_create_lookup(conn, "labs", ion_data.get("hco3_lab", "")),
        get_or_create_lookup(conn, "labs", ion_data.get("f_lab", "")),
        *[_float_or_none(ion_data.get(f)) for f in ION_FIELDS],
    ))
    conn.commit()


def _insert_isotope(conn: sqlite3.Connection, sample_id: int, iso_data: dict | None) -> None:
    if not iso_data:
        return
    conn.execute("""
        INSERT INTO isotope_data (
            sample_id, sr87_sr86, sr_2sigma, sr_standard_value, sr_standard_name
        ) VALUES (?, ?, ?, ?, ?)
    """, (
        sample_id,
        _float_or_none(iso_data.get("sr87_sr86")),
        _float_or_none(iso_data.get("sr_2sigma")),
        _float_or_none(iso_data.get("sr_standard_value")),
        iso_data.get("sr_standard_name", ""),
    ))
    conn.commit()


TRACE_FIELDS = [
    "br_ppm", "no2_ppm", "po4_ppm",
    "li_ppb", "b_ppb", "al_ppb", "si_ppb", "p_ppb",
    "ti_ppb", "v_ppb", "cr_ppb", "mn_ppb", "fe_ppb",
    "co_ppb", "ni_ppb", "cu_ppb", "zn_ppb", "as_ppb",
    "se_ppb", "rb_ppb", "zr_ppb", "mo_ppb", "ag_ppb",
    "cd_ppb", "sn_ppb", "sb_ppb", "cs_ppb", "ba_ppb",
    "tl_ppb", "pb_ppb", "bi_ppb", "th_ppb", "u_ppb",
    "caffeine_ngl", "caffeine_ppm",
]


def _insert_trace(conn: sqlite3.Connection, sample_id: int, trace_data: dict | None) -> None:
    if not trace_data:
        return
    conn.execute(f"""
        INSERT INTO trace_elements (
            sample_id, {', '.join(TRACE_FIELDS)}
        ) VALUES (?, {', '.join('?' for _ in TRACE_FIELDS)})
    """, (
        sample_id,
        *[_float_or_none(trace_data.get(f)) for f in TRACE_FIELDS],
    ))
    conn.commit()


def parse_issue_body(body: str) -> dict:
    """
    Parse the issue body as JSON.

    Expected top-level fields (from Pipedream):
    {
        "watershed": "Buckskin Gulch",
        "site_classification": "Spring",
        "sample_name": "360 Drapery Spring",
        "map_number": "BUC-7",
        "collection_datetime": "2024-01-15T10:30:00",
        "filtered_unfiltered": "Filtered",
        "flow_condition": "Baseflow",
        "conductivity_us": 450.2,
        "ph": 7.8,
        "temp_deg_c": 18.3,
        "latitude": 37.0512,
        "longitude": -111.9843,
        "samplers": "John Doe",
        "comments": "Clear water, no odor",

        "ion_concentrations_mgl": { "ca": 55.1, "na": 12.3, ... },
        "isotope_data": { "sr87_sr86": 0.70921, ... },
        "trace_elements": { "li_ppb": 3.2, "ba_ppb": 45.6, ... }
    }
    """
    try:
        return json.loads(body)
    except json.JSONDecodeError:
        if "```json" in body:
            start = body.find("```json") + 7
            end = body.find("```", start)
            return json.loads(body[start:end].strip())
        elif "```" in body:
            start = body.find("```") + 3
            end = body.find("```", start)
            return json.loads(body[start:end].strip())
        else:
            raise ValueError(f"Could not parse issue body as JSON: {body[:200]}")


def main():
    parser = argparse.ArgumentParser(description="Process a form submission from a GitHub Issue")
    parser.add_argument("--issue-body", required=True, help="The issue body content (JSON)")
    parser.add_argument("--issue-number", required=True, type=int, help="The GitHub issue number")
    args = parser.parse_args()

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    data = parse_issue_body(args.issue_body)
    print(f"Parsed submission data: {json.dumps(data, indent=2)}")

    conn = sqlite3.connect(DB_PATH)
    try:
        init_db(conn)
        record_id = insert_sample(conn, data, args.issue_number)
        print(f"Successfully inserted record with ID: {record_id}")

        count = conn.execute("SELECT COUNT(*) FROM master").fetchone()[0]
        print(f"Total records in database: {count}")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
