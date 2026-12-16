"""Write watersheds.db as a single MySQL 8 dump (schema + data).

    python3 venv/translators/export_mysql.py \
        [venv/outputs/watersheds/watersheds.db] [venv/outputs/watersheds/watersheds.mysql.sql]

Load it into an empty database:

    mysql -u <user> -h <host> <database> -p < watersheds.mysql.sql

The schema mirrors the SQLite one, with these deliberate differences:
  * Timestamps are DATETIME (SQLite stores ISO-8601 text).
  * Columns behind a UNIQUE key use utf8mb4_bin. SQLite compares text
    byte-for-byte; MySQL's default collation is case/accent-insensitive and
    would reject rows SQLite treats as distinct. Other text columns use the
    case-insensitive default so searches behave naturally.
  * Foreign keys are enforced.
  * idx_sites_code is dropped: the UNIQUE key on site_code already indexes it.
  * MySQL cannot store infinity/NaN, so those values load as NULL (reported
    on stderr).

Primary keys are copied as-is so every foreign key lines up. The dump never
drops anything; to reload, drop the tables/views first (see DROP_SQL below,
which is written as a comment at the top of the dump).
"""

from __future__ import annotations

import math
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB = ROOT / "outputs" / "watersheds" / "watersheds.db"
ROWS_PER_INSERT = 500

TABLE_OPTS = "ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci"

AC_TEXT_COLS = [
    "Sample ID", "Participants", "Sampling day", "Clear/ discolored", "Type",
    "Treatment", "Temperature (Hot/Cold)", "Water flowing time (min)",
    "Temperature (°C)",
]
AC_COLS = (
    [(c, "TEXT") for c in AC_TEXT_COLS]
    + [("pH", "DOUBLE")]
    + [(c, "TEXT") for c in [
        "TDS (ppm)", "TDS>500", "Conductivity (μS/cm)", "ln TDS",
        "Alkalinity (meq)", "Bicarbonate (mg/L)"]]
    + [("Fluoride (ppm)", "DOUBLE")]
    + [(c, "TEXT") for c in [
        "Cations filtration", "Na (ppb)", "Mg (ppb)", "Al (ppb)", "K (ppb)",
        "Ca (ppb)", "Mn (ppb)", "Fe (ppb)", "Ni (ppb)", "Cu (ppb)", "As (ppb)",
        "Sr (ppb)", "Pb (ppb)", "F (ppm)", "Cl (ppm)", "NO2 (ppm)", "Br (ppm)",
        "NO3 (ppm)", "SO4 (ppm)", "PO4 (ppm)", "Charge balance (%)",
        "Hardness (mg/L)", "Total coliforms (MPN/100 mL)", "E. coli (MPN/100 mL)"]]
    + [("87Sr/86Sr", "DOUBLE"), ("87Sr/86Sr 2 sigma absolute st. error", "DOUBLE"),
       ("Comments", "TEXT"), ("SO4+Cl (ppm)", "DOUBLE"), ("Ca/Sr (ppb/pbb)", "DOUBLE"),
       ("collection_date", "DATETIME")]
)


def _q(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


AC_DDL = (
    "-- Raw Austin water-quality sheet, kept column-for-column (no primary key,\n"
    "-- like the SQLite original).\n"
    "CREATE TABLE ac_water_quality (\n"
    + ",\n".join(f"    {_q(c):<40} {t} NULL" for c, t in AC_COLS)
    + f"\n) {TABLE_OPTS};\n"
)

SCHEMA_SQL = f"""
CREATE TABLE sites (
    site_id        INT          NOT NULL AUTO_INCREMENT,
    site_code      VARCHAR(64)  COLLATE utf8mb4_bin NULL,
    site_name      VARCHAR(255) COLLATE utf8mb4_bin NOT NULL,
    latitude       DOUBLE       NULL,
    longitude      DOUBLE       NULL,
    watershed      VARCHAR(100) NULL,
    notes          TEXT         NULL,
    description    TEXT         NULL,
    classification VARCHAR(100) NULL,
    unresolved     TINYINT(1)   NOT NULL DEFAULT 0,
    PRIMARY KEY (site_id),
    UNIQUE KEY uq_sites_code (site_code),
    UNIQUE KEY uq_sites_name_location (site_name, latitude, longitude)
) {TABLE_OPTS};

CREATE TABLE site_aliases (
    alias_id         INT          NOT NULL AUTO_INCREMENT,
    site_id          INT          NOT NULL,
    alias            VARCHAR(255) NOT NULL,
    normalized_alias VARCHAR(255) COLLATE utf8mb4_bin NOT NULL,
    PRIMARY KEY (alias_id),
    UNIQUE KEY uq_site_aliases (site_id, normalized_alias),
    KEY idx_site_aliases_norm (normalized_alias),
    CONSTRAINT fk_site_aliases_site FOREIGN KEY (site_id) REFERENCES sites (site_id)
) {TABLE_OPTS};

CREATE TABLE site_descriptions (
    description_id         INT          NOT NULL AUTO_INCREMENT,
    site_id                INT          NOT NULL,
    description            VARCHAR(500) NOT NULL,
    normalized_description VARCHAR(500) COLLATE utf8mb4_bin NOT NULL,
    PRIMARY KEY (description_id),
    UNIQUE KEY uq_site_descriptions (site_id, normalized_description),
    KEY idx_site_descriptions_norm (normalized_description),
    CONSTRAINT fk_site_descriptions_site FOREIGN KEY (site_id) REFERENCES sites (site_id)
) {TABLE_OPTS};

CREATE TABLE samples (
    sample_id       INT          NOT NULL AUTO_INCREMENT,
    site_id         INT          NOT NULL,
    sample_datetime DATETIME     NULL,
    date_unknown    TINYINT(1)   NOT NULL DEFAULT 0,
    sample_label    VARCHAR(100) NULL,
    sample_key      VARCHAR(255) COLLATE utf8mb4_bin NOT NULL,
    comments        TEXT         NULL,
    samplers        VARCHAR(255) NULL,
    PRIMARY KEY (sample_id),
    UNIQUE KEY uq_samples_key (sample_key),
    KEY idx_samples_site (site_id),
    KEY idx_samples_datetime (sample_datetime),
    CONSTRAINT fk_samples_site FOREIGN KEY (site_id) REFERENCES sites (site_id)
) {TABLE_OPTS};

CREATE TABLE field_results (
    sample_id          INT    NOT NULL,
    ph                 DOUBLE NULL,
    temperature_c      DOUBLE NULL,
    conductivity_us    DOUBLE NULL,
    tds_mgl            DOUBLE NULL,
    alkalinity_meq     DOUBLE NULL,
    total_coliform_mpn DOUBLE NULL,
    ecoli_mpn          DOUBLE NULL,
    PRIMARY KEY (sample_id),
    CONSTRAINT fk_field_results_sample FOREIGN KEY (sample_id) REFERENCES samples (sample_id)
) {TABLE_OPTS};

CREATE TABLE labs (
    lab_id               INT          NOT NULL AUTO_INCREMENT,
    lab_name             VARCHAR(100) COLLATE utf8mb4_bin NOT NULL,
    certification_number VARCHAR(100) NULL,
    contact_info         TEXT         NULL,
    PRIMARY KEY (lab_id),
    UNIQUE KEY uq_labs_name (lab_name)
) {TABLE_OPTS};

CREATE TABLE lab_submissions (
    lab_submission_id     INT          NOT NULL AUTO_INCREMENT,
    submission_key        VARCHAR(255) COLLATE utf8mb4_bin NOT NULL,
    sample_id             INT          NOT NULL,
    lab_id                INT          NOT NULL,
    date_submitted        DATETIME     NULL,
    date_results_received DATETIME     NULL,
    report_reference      VARCHAR(255) NULL,
    PRIMARY KEY (lab_submission_id),
    UNIQUE KEY uq_lab_submissions_key (submission_key),
    KEY idx_lab_submissions_sample (sample_id),
    KEY idx_lab_submissions_lab (lab_id),
    CONSTRAINT fk_lab_submissions_sample FOREIGN KEY (sample_id) REFERENCES samples (sample_id),
    CONSTRAINT fk_lab_submissions_lab    FOREIGN KEY (lab_id)    REFERENCES labs (lab_id)
) {TABLE_OPTS};

CREATE TABLE lab_results (
    lab_result_id         INT          NOT NULL AUTO_INCREMENT,
    result_key            VARCHAR(255) COLLATE utf8mb4_bin NOT NULL,
    lab_submission_id     INT          NOT NULL,
    analyte               VARCHAR(100) NOT NULL,
    value                 DOUBLE       NULL,
    unit                  VARCHAR(32)  NULL,
    detection_limit_lower DOUBLE       NULL,
    detection_limit_upper DOUBLE       NULL,
    method                VARCHAR(64)  NULL,
    PRIMARY KEY (lab_result_id),
    UNIQUE KEY uq_lab_results_key (result_key),
    KEY idx_lab_results_submission (lab_submission_id),
    KEY idx_lab_results_analyte (analyte),
    CONSTRAINT fk_lab_results_submission FOREIGN KEY (lab_submission_id)
        REFERENCES lab_submissions (lab_submission_id)
) {TABLE_OPTS};

{AC_DDL}"""

VIEWS_SQL = """
CREATE VIEW v_samples_full AS
SELECT s.sample_id, si.site_code, si.site_name, si.classification, si.watershed,
       s.sample_datetime, s.date_unknown, s.sample_label, s.samplers,
       fr.ph, fr.temperature_c, fr.conductivity_us, fr.tds_mgl, fr.alkalinity_meq,
       fr.total_coliform_mpn, fr.ecoli_mpn
FROM samples s
JOIN sites si ON s.site_id = si.site_id
LEFT JOIN field_results fr ON s.sample_id = fr.sample_id;

CREATE VIEW v_lab_results_full AS
SELECT lr.lab_result_id, s.sample_id, si.site_code, si.site_name, si.classification,
       si.watershed, s.sample_datetime, s.date_unknown, l.lab_name,
       ls.date_submitted, ls.date_results_received,
       lr.analyte, lr.value, lr.unit, lr.detection_limit_lower,
       lr.detection_limit_upper, lr.method
FROM lab_results lr
JOIN lab_submissions ls ON lr.lab_submission_id = ls.lab_submission_id
JOIN labs l             ON ls.lab_id = l.lab_id
JOIN samples s          ON ls.sample_id = s.sample_id
JOIN sites si           ON s.site_id = si.site_id;
"""

DROP_SQL = (
    "DROP VIEW IF EXISTS v_lab_results_full, v_samples_full; "
    "DROP TABLE IF EXISTS ac_water_quality, lab_results, lab_submissions, labs, "
    "field_results, samples, site_descriptions, site_aliases, sites;"
)

#: Parents before children, so foreign keys hold at every step.
TABLES = (
    "sites", "site_aliases", "site_descriptions", "samples", "field_results",
    "labs", "lab_submissions", "lab_results", "ac_water_quality",
)

#: Columns stored as ISO-8601 text in SQLite that become DATETIME.
DATETIME_COLS = {
    ("samples", "sample_datetime"),
    ("lab_submissions", "date_submitted"),
    ("lab_submissions", "date_results_received"),
    ("ac_water_quality", "collection_date"),
}

_ESCAPES = str.maketrans({
    "\\": "\\\\", "'": "\\'", "\0": "\\0", "\n": "\\n", "\r": "\\r", "\x1a": "\\Z",
})


def _literal(value) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, bytes):
        return "0x" + value.hex() if value else "''"
    return "'" + str(value).translate(_ESCAPES) + "'"


def _check_columns(con: sqlite3.Connection, table: str, expected: list[str]) -> None:
    actual = [r[1] for r in con.execute(f"PRAGMA table_info({_q(table)})")]
    if actual != expected:
        raise SystemExit(
            f"{table}: SQLite columns changed; update export_mysql.py.\n"
            f"  sqlite: {actual}\n  mysql:  {expected}"
        )


def _expected_columns() -> dict[str, list[str]]:
    """Column lists parsed from SCHEMA_SQL, so the DDL is the single source."""
    cols: dict[str, list[str]] = {}
    current = None
    for line in SCHEMA_SQL.splitlines():
        s = line.strip()
        if s.startswith("CREATE TABLE "):
            current = s.split()[2]
            cols[current] = []
        elif current and s.startswith(")"):
            current = None
        elif current and s and not s.startswith(("PRIMARY", "UNIQUE", "KEY", "CONSTRAINT", "REFERENCES", "--")):
            name = s[1:s.index("`", 1)] if s.startswith("`") else s.split()[0]
            cols[current].append(name)
    return cols


def export(db_path: Path, out) -> dict[str, int]:
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    expected = _expected_columns()
    for table in TABLES:
        _check_columns(con, table, expected[table])

    out.write(f"-- MySQL 8 dump of {db_path.name}, generated by translators/export_mysql.py\n")
    out.write("-- Load into an empty database:  mysql -u USER -h HOST DB -p < this_file.sql\n")
    out.write(f"-- To reload over an earlier import, first run:\n--   {DROP_SQL}\n\n")
    out.write("SET NAMES utf8mb4;\n")
    # Our escaping assumes backslash escapes are on; pin the mode rather than
    # inherit the server's setting.
    out.write("SET SESSION sql_mode = 'STRICT_TRANS_TABLES,NO_ENGINE_SUBSTITUTION';\n")
    out.write(SCHEMA_SQL)
    out.write(VIEWS_SQL)
    out.write("\nSTART TRANSACTION;\n")

    counts: dict[str, int] = {}
    for table in TABLES:
        cols = expected[table]
        col_sql = ", ".join(_q(c) for c in cols)
        dt_idx = {i for i, c in enumerate(cols) if (table, c) in DATETIME_COLS}
        insert = f"INSERT INTO {_q(table)} ({col_sql}) VALUES\n"
        out.write(f"\n-- {table}\n")
        batch: list[str] = []
        n = 0
        for row in con.execute(f"SELECT {col_sql} FROM {_q(table)}"):
            vals = []
            for i, v in enumerate(row):
                if isinstance(v, float) and not math.isfinite(v):
                    print(f"warning: {table}.{cols[i]} = {v} in row {row[0]!r} -> NULL",
                          file=sys.stderr)
                    v = None
                elif i in dt_idx and isinstance(v, str):
                    v = v.replace("T", " ", 1)
                vals.append(_literal(v))
            batch.append("(" + ", ".join(vals) + ")")
            n += 1
            if len(batch) == ROWS_PER_INSERT:
                out.write(insert + ",\n".join(batch) + ";\n")
                batch = []
        if batch:
            out.write(insert + ",\n".join(batch) + ";\n")
        counts[table] = n

    out.write("\nCOMMIT;\n")
    con.close()
    return counts


if __name__ == "__main__":
    db = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DB
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else db.with_suffix(".mysql.sql")
    with dest.open("w", encoding="utf-8") as fh:
        counts = export(db, fh)
    for t, n in counts.items():
        print(f"{t:20} {n:>7}", file=sys.stderr)
    print(f"wrote {dest}", file=sys.stderr)
