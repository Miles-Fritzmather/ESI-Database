from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Callable
import sqlite3
import sys

import pandas as pd  # type: ignore

import analyte_registry
import site_registry


@dataclass(frozen=True)
class ExtractorSpec:
    key: str
    name: str
    parse_excel: Callable[[str], pd.DataFrame]


# Raw watershed strings seen during injection that are not canonical watersheds. Accumulated
# across a build and reported (then cleared) by :func:`finalize_database`.
_UNRECOGNIZED_WATERSHEDS: dict[str, int] = {}


REQUIRED_COLUMNS = [
    "site_name", "latitude", "longitude", "watershed",
    "sample_datetime", "sample_label", "sample_key", "comments",
    "ph", "temperature_c", "conductivity_us", "tds_mgl", "alkalinity_meq",
    "total_coliform_mpn", "ecoli_mpn",
    "lab_name", "date_submitted", "date_results_received", "report_reference",
    "analyte",
    "value",
    "unit",
    "detection_limit_lower",
    "detection_limit_upper",
    "method",
]


def load_extractor_spec(extractor_name: str) -> ExtractorSpec:
    from extractors import EXTRACTORS  # type: ignore[import-not-found]

    spec = EXTRACTORS.get(extractor_name)
    if spec is None:
        available = ", ".join(sorted(EXTRACTORS.keys()))
        raise ValueError(f"Unknown extractor '{extractor_name}'. Available extractors: {available}")
    return spec


def inject_dataframe_to_db(spec: ExtractorSpec, input_xlsx: str, output_db: str) -> None:
    print(f"Extractor: {spec.name}")
    print(f"Input:     {input_xlsx}")
    print(f"Output:    {output_db}")
    print("\n[1/4] Extracting canonical dataframe...")
    df = spec.parse_excel(input_xlsx)
    _validate_canonical_dataframe(df)
    print(f"  Extracted {len(df)} rows")
    print("\n[2/4] Creating/updating unified schema...")
    conn = sqlite3.connect(output_db)
    create_schema(conn)
    print("\n[3/4] Appending rows to unified schema...")
    populate_database(conn, df)
    print("\n[4/4] Creating/updating views...")
    create_views(conn)
    print_summary(conn)
    conn.close()
    print(f"\nDatabase saved to: {output_db}")


def _validate_canonical_dataframe(df: pd.DataFrame) -> None:
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Extractor dataframe is missing required columns: {', '.join(missing)}")


def _normalize(value):
    if pd.isna(value):
        return None
    if isinstance(value, str):
        value = value.strip()
        if value == "":
            return None
    return value


def _to_iso_datetime(value):
    value = _normalize(value)
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return value.isoformat()
    return str(value)


def _text(value, fallback: str | None = None) -> str | None:
    value = _normalize(value)
    return fallback if value is None else str(value)


_SAMPLER_SPLIT_RE = re.compile(r"\s*(?:,|;|&|\+|\band\b)\s*", re.IGNORECASE)


def parse_samplers(value) -> list[str] | None:
    """Split a spreadsheet 'Sampled By' / 'Samplers' cell into a list of name strings.

    Handles ``VY, DB``, ``Pagán, Siegel & Bahamón``, ``Mashal and David``, and an already-
    parsed list. Returns ``None`` when there are no names.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (list, tuple)):
        parts = [str(x).strip() for x in value]
    else:
        s = str(value).strip()
        if not s or s.lower() in {"nan", "none", "-"}:
            return None
        parts = _SAMPLER_SPLIT_RE.split(s)
    names: list[str] = []
    seen: set[str] = set()
    skip = {"", "nan", "none", "-"}
    for part in parts:
        if part is None or (isinstance(part, float) and pd.isna(part)):
            continue
        name = str(part).strip()
        if name.lower() in skip:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        names.append(name)
    return names or None


def _samplers_json(row) -> str | None:
    raw = row.get("samplers") if hasattr(row, "get") else None
    names = parse_samplers(raw)
    if not names:
        return None
    return json.dumps(names, ensure_ascii=False)


def _to_float(value):
    value = _normalize(value)
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and pd.isna(value):
            return None
        return float(value)
    if isinstance(value, str):
        s = value.strip().replace(",", "")
        if s.endswith("%"):
            s = s[:-1].strip()
        if not s:
            return None
        try:
            return float(s)
        except ValueError:
            return None
    return None


def _lab_value_and_detection_limits(row) -> tuple[float | None, float | None, float | None]:
    """Return (value, detection_limit_lower, detection_limit_upper).

    Values below/above reporting limits may be encoded as ``< 0.5`` / ``> 100`` strings
    in the canonical dataframe; those become ``float('-inf')`` / ``float('inf')`` with the
    parsed bound stored on the corresponding limit column when absent.
    """
    dl_lo = _to_float(row.get("detection_limit_lower"))
    dl_hi = _to_float(row.get("detection_limit_upper"))
    legacy = _to_float(row.get("detection_limit"))
    if dl_lo is None and legacy is not None:
        dl_lo = legacy

    raw = _normalize(row.get("value"))
    if raw is None:
        return None, dl_lo, dl_hi

    if isinstance(raw, (int, float)):
        if isinstance(raw, float) and pd.isna(raw):
            return None, dl_lo, dl_hi
        v = float(raw)
        return v, dl_lo, dl_hi

    if isinstance(raw, str):
        s = raw.strip().replace(",", "")
        if not s:
            return None, dl_lo, dl_hi
        low = s.lower()
        if low in ("inf", "+inf", "infinity", "+infinity"):
            return float("inf"), dl_lo, dl_hi
        if low in ("-inf", "-infinity"):
            return float("-inf"), dl_lo, dl_hi

        m = re.match(r"^<\s*([0-9.+\-eE]+)", s)
        if m:
            lim = _to_float(m.group(1))
            if dl_lo is None:
                dl_lo = lim
            return float("-inf"), dl_lo, dl_hi

        m = re.match(r"^>\s*([0-9.+\-eE]+)", s)
        if m:
            lim = _to_float(m.group(1))
            if dl_hi is None:
                dl_hi = lim
            return float("inf"), dl_lo, dl_hi

    v = _to_float(raw)
    return v, dl_lo, dl_hi


def migrate_lab_results_schema(conn: sqlite3.Connection) -> None:
    """Add split detection-limit columns; migrate legacy ``detection_limit``; drop it when supported."""
    c = conn.cursor()
    c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lab_results'")
    if not c.fetchone():
        return
    c.execute("PRAGMA table_info(lab_results)")
    col_names = [row[1] for row in c.fetchall()]
    if "detection_limit_lower" not in col_names:
        c.execute("ALTER TABLE lab_results ADD COLUMN detection_limit_lower REAL")
    if "detection_limit_upper" not in col_names:
        c.execute("ALTER TABLE lab_results ADD COLUMN detection_limit_upper REAL")
    if "detection_limit" in col_names:
        c.execute(
            "UPDATE lab_results SET detection_limit_lower = detection_limit "
            "WHERE detection_limit IS NOT NULL AND detection_limit_lower IS NULL"
        )
        try:
            c.execute("ALTER TABLE lab_results DROP COLUMN detection_limit")
        except sqlite3.OperationalError:
            pass
    conn.commit()


def migrate_samples_schema(conn: sqlite3.Connection) -> None:
    """Add ``date_unknown`` and ``samplers`` to an older ``samples`` table. DBs are normally
    rebuilt from scratch, so this only matters when reusing an existing file."""
    c = conn.cursor()
    c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='samples'")
    if not c.fetchone():
        return
    c.execute("PRAGMA table_info(samples)")
    cols = [row[1] for row in c.fetchall()]
    if "date_unknown" not in cols:
        c.execute("ALTER TABLE samples ADD COLUMN date_unknown INTEGER NOT NULL DEFAULT 0")
    if "samplers" not in cols:
        c.execute("ALTER TABLE samples ADD COLUMN samplers TEXT")
    conn.commit()


def migrate_sites_schema(conn: sqlite3.Connection) -> None:
    """Add the registry columns (``site_code``, ``notes``, ``unresolved``, ``classification``)
    to an older ``sites`` table if it predates the site-registry work. DBs are normally
    rebuilt from scratch, so this is only for reusing an existing file."""
    c = conn.cursor()
    c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sites'")
    if not c.fetchone():
        return
    c.execute("PRAGMA table_info(sites)")
    cols = [row[1] for row in c.fetchall()]
    if "site_code" not in cols:
        c.execute("ALTER TABLE sites ADD COLUMN site_code TEXT")
    if "notes" not in cols:
        c.execute("ALTER TABLE sites ADD COLUMN notes TEXT")
    if "description" not in cols:
        c.execute("ALTER TABLE sites ADD COLUMN description TEXT")
    if "classification" not in cols:
        c.execute("ALTER TABLE sites ADD COLUMN classification TEXT")
    if "unresolved" not in cols:
        c.execute("ALTER TABLE sites ADD COLUMN unresolved INTEGER NOT NULL DEFAULT 0")
    conn.commit()


def create_schema(conn: sqlite3.Connection) -> None:
    c = conn.cursor()
    c.execute(
        "CREATE TABLE IF NOT EXISTS sites ("
        "site_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "site_code TEXT, "
        "site_name TEXT NOT NULL, "
        "latitude REAL, longitude REAL, "
        "watershed TEXT, "
        "notes TEXT, "
        "description TEXT, "
        "classification TEXT, "
        "unresolved INTEGER NOT NULL DEFAULT 0, "
        "UNIQUE(site_code), "
        "UNIQUE(site_name, latitude, longitude))"
    )
    migrate_sites_schema(conn)
    c.execute(
        "CREATE TABLE IF NOT EXISTS site_aliases ("
        "alias_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "site_id INTEGER NOT NULL REFERENCES sites(site_id), "
        "alias TEXT NOT NULL, "
        "normalized_alias TEXT NOT NULL, "
        "UNIQUE(site_id, normalized_alias))"
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_site_aliases_norm ON site_aliases(normalized_alias)")
    # Descriptions are prose about a site, so they are kept out of site_aliases - but the raw
    # data files label samples with exactly that prose, and one site_code can pick up a
    # different description from each registry sheet it appears on (only one of which fits in
    # sites.description). They get their own table so every one stays resolvable.
    c.execute(
        "CREATE TABLE IF NOT EXISTS site_descriptions ("
        "description_id INTEGER PRIMARY KEY AUTOINCREMENT, "
        "site_id INTEGER NOT NULL REFERENCES sites(site_id), "
        "description TEXT NOT NULL, "
        "normalized_description TEXT NOT NULL, "
        "UNIQUE(site_id, normalized_description))"
    )
    c.execute(
        "CREATE INDEX IF NOT EXISTS idx_site_descriptions_norm "
        "ON site_descriptions(normalized_description)"
    )
    c.execute("CREATE INDEX IF NOT EXISTS idx_sites_code ON sites(site_code)")
    c.execute("CREATE TABLE IF NOT EXISTS samples (sample_id INTEGER PRIMARY KEY AUTOINCREMENT, site_id INTEGER NOT NULL REFERENCES sites(site_id), sample_datetime TEXT, date_unknown INTEGER NOT NULL DEFAULT 0, sample_label TEXT, sample_key TEXT NOT NULL UNIQUE, comments TEXT, samplers TEXT)")
    migrate_samples_schema(conn)
    c.execute("CREATE TABLE IF NOT EXISTS field_results (sample_id INTEGER PRIMARY KEY REFERENCES samples(sample_id), ph REAL, temperature_c REAL, conductivity_us REAL, tds_mgl REAL, alkalinity_meq REAL, total_coliform_mpn REAL, ecoli_mpn REAL)")
    c.execute("CREATE TABLE IF NOT EXISTS labs (lab_id INTEGER PRIMARY KEY AUTOINCREMENT, lab_name TEXT UNIQUE NOT NULL, certification_number TEXT, contact_info TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS lab_submissions (lab_submission_id INTEGER PRIMARY KEY AUTOINCREMENT, submission_key TEXT UNIQUE NOT NULL, sample_id INTEGER NOT NULL REFERENCES samples(sample_id), lab_id INTEGER NOT NULL REFERENCES labs(lab_id), date_submitted TEXT, date_results_received TEXT, report_reference TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS lab_results (lab_result_id INTEGER PRIMARY KEY AUTOINCREMENT, result_key TEXT UNIQUE NOT NULL, lab_submission_id INTEGER NOT NULL REFERENCES lab_submissions(lab_submission_id), analyte TEXT NOT NULL, value REAL, unit TEXT, detection_limit_lower REAL, detection_limit_upper REAL, method TEXT)")
    migrate_lab_results_schema(conn)
    c.execute("CREATE INDEX IF NOT EXISTS idx_samples_site ON samples(site_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_samples_datetime ON samples(sample_datetime)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_lab_submissions_sample ON lab_submissions(sample_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_lab_results_submission ON lab_results(lab_submission_id)")
    c.execute("CREATE INDEX IF NOT EXISTS idx_lab_results_analyte ON lab_results(analyte)")
    conn.commit()


def _resolve_or_create_site(conn: sqlite3.Connection, row) -> int:
    """Attach a row to its canonical site, trying the strongest identity first:

    1. **Site code** - ``site_code_raw`` (the Map Number / Site ID column the extractor
       surfaces) resolved against the registry with format folds (:func:`resolve_code`).
    2. **Name/alias** - normalized-exact match of the descriptive name (:func:`resolve_site`).
    3. **Coordinates** - exact-ish lat/lon match to a coded site (:func:`resolve_by_coords`),
       for sources like Boggy that have no code but registry-matching coordinates.

    On a hit, backfill the canonical site's lat/lon/watershed from the data row if the
    registry left them blank. On a miss, get-or-create an unresolved site by ``(name, lat,
    lon)`` with ``site_code`` NULL and ``unresolved = 1`` - the row is kept and flagged, with
    the best-guess name preserved.

    Coordinates and the watershed name are canonicalized *here*, before any of that, so both
    matching and storage use the same conventions as the registry: signed decimal degrees
    (many sources record longitude as an unsigned "Long W" magnitude), and one spelling per
    watershed ("Boggy Creek"/"N Onion" fold onto "Boggy"/"Onion").
    """
    site_name = _text(row["site_name"], fallback="Unknown Site")
    raw_watershed = _text(row["watershed"])
    # Only canonical watersheds are stored. An unrecognized value (a classification/agency
    # string that leaked into the watershed column, e.g. "Municipal Waste Water", "CoA") is
    # dropped to NULL and recorded for the end-of-build report, rather than passed through as
    # its own spurious watershed.
    watershed = site_registry.normalize_watershed(raw_watershed)
    if watershed is None and raw_watershed:
        _UNRECOGNIZED_WATERSHEDS[raw_watershed] = _UNRECOGNIZED_WATERSHEDS.get(raw_watershed, 0) + 1
    lat = site_registry.normalize_coord(_to_float(row["latitude"]), "lat")
    lon = site_registry.normalize_coord(_to_float(row["longitude"]), "lon")
    raw_code = _text(row.get("site_code_raw")) if hasattr(row, "get") else None

    site_id = None
    if raw_code:
        site_id = site_registry.resolve_code(conn, raw_code)
    if site_id is None:
        site_id = site_registry.resolve_site(conn, site_name, watershed)
    if site_id is None:
        site_id = site_registry.resolve_by_coords(conn, lat, lon)
    if site_id is not None:
        _backfill_site_fields(conn, site_id, lat, lon, watershed)
        return site_id

    existing = _find_unresolved_site(conn, site_name, lat, lon, watershed)
    if existing is not None:
        _backfill_site_fields(conn, existing, lat, lon, watershed)
        return existing

    c = conn.cursor()
    c.execute(
        "INSERT INTO sites (site_code, site_name, latitude, longitude, watershed, unresolved) "
        "VALUES (NULL, ?, ?, ?, ?, 1)",
        (site_name, lat, lon, watershed),
    )
    return int(c.lastrowid)


def _find_unresolved_site(conn: sqlite3.Connection, site_name: str, lat, lon, watershed) -> int | None:
    """Find an existing unresolved site that is the same place as this row.

    Two rows are the same unresolved site when their names match ignoring case (one file
    writes "US McKinney Falls Rep", another "... rep") and their coordinates do not
    contradict each other - equal within :func:`site_registry.resolve_by_coords`'s tolerance,
    or absent on one side, since some source files carry coordinates and others do not. A
    differing watershed keeps them apart.
    """
    na = site_registry.normalize_name(site_name)
    if not na:
        return None
    tol = 5e-4
    for site_id, name, s_lat, s_lon, s_ws in conn.execute(
        "SELECT site_id, site_name, latitude, longitude, watershed FROM sites WHERE unresolved = 1"
    ).fetchall():
        if site_registry.normalize_name(name) != na:
            continue
        if watershed and s_ws and str(s_ws) != str(watershed):
            continue
        coords_known = lat is not None and lon is not None and s_lat is not None and s_lon is not None
        if coords_known and (abs(float(s_lat) - lat) > tol or abs(float(s_lon) - lon) > tol):
            continue  # same name, genuinely different place
        return int(site_id)
    return None


def _backfill_site_fields(conn: sqlite3.Connection, site_id: int, lat, lon, watershed) -> None:
    """Fill a resolved site's lat/lon/watershed from a data row when the registry left them
    blank. Never overwrites a value the registry already provided."""
    c = conn.cursor()
    cur = c.execute(
        "SELECT latitude, longitude, watershed FROM sites WHERE site_id = ?", (site_id,)
    ).fetchone()
    if cur is None:
        return
    cur_lat, cur_lon, cur_ws = cur
    if cur_lat is None and lat is not None:
        c.execute("UPDATE sites SET latitude = ? WHERE site_id = ?", (lat, site_id))
    if cur_lon is None and lon is not None:
        c.execute("UPDATE sites SET longitude = ? WHERE site_id = ?", (lon, site_id))
    if (cur_ws is None or str(cur_ws).strip() == "") and watershed:
        c.execute("UPDATE sites SET watershed = ? WHERE site_id = ?", (watershed, site_id))


def _get_or_create_sample(conn: sqlite3.Connection, row, site_id: int) -> int:
    """Get-or-create a sample. An unparseable date is stored as SQL ``NULL`` with
    ``date_unknown = 1`` rather than the old ``"unknown"`` string sentinel, so date filters
    and sorting behave. The ``"unknown"`` token survives only inside the autogenerated
    ``sample_key`` string, keeping key generation/uniqueness unchanged."""
    c = conn.cursor()
    sample_datetime = _to_iso_datetime(row["sample_datetime"])
    date_unknown = 1 if sample_datetime is None else 0
    sample_key = _text(row["sample_key"])
    if sample_key is None:
        label = _text(row["sample_label"]) or "na"
        sample_key = f"autogen|{site_id}|{label}|{sample_datetime or 'unknown'}"
    samplers = _samplers_json(row)
    c.execute("SELECT sample_id FROM samples WHERE sample_key = ?", (sample_key,))
    found = c.fetchone()
    if found:
        sample_id = int(found[0])
        if samplers:
            c.execute(
                "UPDATE samples SET samplers = ? WHERE sample_id = ? AND "
                "(samplers IS NULL OR samplers = '')",
                (samplers, sample_id),
            )
        return sample_id
    c.execute(
        "INSERT INTO samples (site_id, sample_datetime, date_unknown, sample_label, "
        "sample_key, comments, samplers) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (site_id, sample_datetime, date_unknown, _text(row["sample_label"]),
         sample_key, _text(row["comments"]), samplers),
    )
    return int(c.lastrowid)


def _upsert_field_results(conn: sqlite3.Connection, row, sample_id: int) -> None:
    c = conn.cursor()
    c.execute(
        """
        INSERT INTO field_results (sample_id, ph, temperature_c, conductivity_us, tds_mgl, alkalinity_meq, total_coliform_mpn, ecoli_mpn)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(sample_id) DO UPDATE SET
            ph = COALESCE(excluded.ph, field_results.ph),
            temperature_c = COALESCE(excluded.temperature_c, field_results.temperature_c),
            conductivity_us = COALESCE(excluded.conductivity_us, field_results.conductivity_us),
            tds_mgl = COALESCE(excluded.tds_mgl, field_results.tds_mgl),
            alkalinity_meq = COALESCE(excluded.alkalinity_meq, field_results.alkalinity_meq),
            total_coliform_mpn = COALESCE(excluded.total_coliform_mpn, field_results.total_coliform_mpn),
            ecoli_mpn = COALESCE(excluded.ecoli_mpn, field_results.ecoli_mpn)
        """,
        (sample_id, _to_float(row["ph"]), _to_float(row["temperature_c"]), _to_float(row["conductivity_us"]), _to_float(row["tds_mgl"]), _to_float(row["alkalinity_meq"]), _to_float(row["total_coliform_mpn"]), _to_float(row["ecoli_mpn"])),
    )


def _get_or_create_lab(conn: sqlite3.Connection, lab_name: str) -> int:
    c = conn.cursor()
    c.execute("SELECT lab_id FROM labs WHERE lab_name = ?", (lab_name,))
    found = c.fetchone()
    if found:
        return int(found[0])
    c.execute("INSERT INTO labs (lab_name) VALUES (?)", (lab_name,))
    return int(c.lastrowid)


def _get_or_create_submission(conn: sqlite3.Connection, row, sample_id: int, lab_id: int) -> int:
    c = conn.cursor()
    ds = _to_iso_datetime(row["date_submitted"])
    rr = _text(row["report_reference"], fallback="N/A")
    key = f"{sample_id}|{lab_id}|{ds or 'N/A'}|{rr}"
    c.execute("SELECT lab_submission_id FROM lab_submissions WHERE submission_key = ?", (key,))
    found = c.fetchone()
    if found:
        return int(found[0])
    c.execute("INSERT INTO lab_submissions (submission_key, sample_id, lab_id, date_submitted, date_results_received, report_reference) VALUES (?, ?, ?, ?, ?, ?)", (key, sample_id, lab_id, ds, _to_iso_datetime(row["date_results_received"]), rr))
    return int(c.lastrowid)


def _insert_lab_result(conn: sqlite3.Connection, row, submission_id: int) -> None:
    analyte = _text(row["analyte"])
    if analyte is None:
        return
    unit, method = _text(row["unit"]), _text(row["method"])
    # The result_key keys on the RAW analyte + unit so two source spellings that canonicalize
    # to the same analyte in one submission stay distinct rows (INSERT OR IGNORE would else drop
    # the second). What is STORED is the canonical analyte and the unit parsed from the name.
    key = f"{submission_id}|{analyte}|{unit or 'N/A'}|{method or 'N/A'}"
    canon_analyte, canon_unit = analyte_registry.canonicalize(analyte)
    store_unit = canon_unit if canon_unit is not None else unit
    val, dl_lo, dl_hi = _lab_value_and_detection_limits(row)
    c = conn.cursor()
    c.execute(
        "INSERT OR IGNORE INTO lab_results (result_key, lab_submission_id, analyte, value, unit, detection_limit_lower, detection_limit_upper, method) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (key, submission_id, canon_analyte, val, store_unit, dl_lo, dl_hi, method),
    )


def populate_database(conn: sqlite3.Connection, df: pd.DataFrame) -> None:
    for idx, row in df.iterrows():
        site_id = _resolve_or_create_site(conn, row)
        sample_id = _get_or_create_sample(conn, row, site_id)
        _upsert_field_results(conn, row, sample_id)
        lab_name, analyte = _text(row["lab_name"]), _text(row["analyte"])
        if lab_name and analyte:
            lab_id = _get_or_create_lab(conn, lab_name)
            submission_id = _get_or_create_submission(conn, row, sample_id, lab_id)
            _insert_lab_result(conn, row, submission_id)
        if (idx + 1) % 200 == 0:
            print(f"  Processed {idx + 1} rows...")
            conn.commit()
    conn.commit()


def create_views(conn: sqlite3.Connection) -> None:
    c = conn.cursor()
    c.execute("DROP VIEW IF EXISTS v_samples_full")
    c.execute(
        "CREATE VIEW v_samples_full AS SELECT s.sample_id, si.site_code, si.site_name, si.classification, si.watershed, s.sample_datetime, s.date_unknown, s.sample_label, s.samplers, fr.ph, fr.temperature_c, fr.conductivity_us, fr.tds_mgl, fr.alkalinity_meq, fr.total_coliform_mpn, fr.ecoli_mpn FROM samples s JOIN sites si ON s.site_id = si.site_id LEFT JOIN field_results fr ON s.sample_id = fr.sample_id"
    )
    c.execute("DROP VIEW IF EXISTS v_lab_results_full")
    c.execute(
        "CREATE VIEW v_lab_results_full AS SELECT lr.lab_result_id, s.sample_id, si.site_code, si.site_name, si.classification, si.watershed, s.sample_datetime, s.date_unknown, l.lab_name, ls.date_submitted, ls.date_results_received, lr.analyte, lr.value, lr.unit, lr.detection_limit_lower, lr.detection_limit_upper, lr.method FROM lab_results lr JOIN lab_submissions ls ON lr.lab_submission_id = ls.lab_submission_id JOIN labs l ON ls.lab_id = l.lab_id JOIN samples s ON ls.sample_id = s.sample_id JOIN sites si ON s.site_id = si.site_id"
    )
    conn.commit()


def finalize_database(conn: sqlite3.Connection) -> int:
    """Post-injection cleanup: delete unresolved sites that ended up with zero samples.

    These are scraper artifacts - footnote/annotation rows read as sites, and duplicate/
    replicate rows whose sample collided (by sample_key) onto another site, orphaning this
    row. Registry-seeded coded sites with no samples are legitimate (a known location the data
    never referenced) and are kept. Run once after ALL files are injected into the DB.
    """
    c = conn.cursor()
    c.execute(
        "DELETE FROM sites WHERE unresolved = 1 AND site_id NOT IN "
        "(SELECT DISTINCT site_id FROM samples)"
    )
    removed = c.rowcount
    conn.commit()
    if removed:
        print(f"  [finalize] removed {removed} unresolved orphan sites (0 samples)")
    report_implausible_coords(conn)
    report_unrecognized_watersheds()
    report_out_of_range_field_results(conn)
    return removed


def report_unrecognized_watersheds() -> dict[str, int]:
    """Print the raw watershed strings that were dropped to NULL during injection because they
    are not canonical watersheds (see :func:`_resolve_or_create_site`). These are almost always
    classification/agency values that leaked into a source file's watershed column; surfacing
    them lets a real new watershed be added to the alias map instead of silently vanishing.
    Reported once per build, then cleared."""
    dropped = dict(_UNRECOGNIZED_WATERSHEDS)
    _UNRECOGNIZED_WATERSHEDS.clear()
    if dropped:
        print(f"  [finalize] {len(dropped)} unrecognized watershed value(s) dropped to NULL "
              f"(add to WATERSHED_ALIASES if a real watershed):")
        for value, n in sorted(dropped.items(), key=lambda kv: -kv[1]):
            print(f"      {value!r} x{n}")
    return dropped


def report_out_of_range_field_results(conn: sqlite3.Connection) -> list[tuple]:
    """Print field measurements that are physically impossible - pH outside 0-14, or a
    negative concentration/count. Like :func:`report_implausible_coords`, these are reported
    rather than corrected: guessing the intended value would fabricate data. The website
    currently clamps pH to hide these; fixing them at the source removes the need for that."""
    bad = conn.execute(
        "SELECT sample_id, ph, temperature_c, conductivity_us, tds_mgl, alkalinity_meq, "
        "total_coliform_mpn, ecoli_mpn FROM field_results WHERE "
        "(ph IS NOT NULL AND (ph < 0 OR ph > 14)) "
        "OR conductivity_us < 0 OR tds_mgl < 0 OR total_coliform_mpn < 0 OR ecoli_mpn < 0"
    ).fetchall()
    if bad:
        print(f"  [finalize] {len(bad)} field_results row(s) with physically impossible "
              f"values (left as-is, review at source):")
        for sample_id, ph, temp, cond, tds, alk, tc, ec in bad:
            issues = []
            if ph is not None and (ph < 0 or ph > 14):
                issues.append(f"pH={ph}")
            for name, v in (("conductivity_us", cond), ("tds_mgl", tds),
                            ("total_coliform_mpn", tc), ("ecoli_mpn", ec)):
                if v is not None and v < 0:
                    issues.append(f"{name}={v}")
            print(f"      sample {sample_id}: {', '.join(issues)}")
    return bad


def report_implausible_coords(conn: sqlite3.Connection) -> list[tuple]:
    """Print any site whose coordinates fall outside the study area.

    Signs are already normalized during injection, so what is left are genuine source typos
    (a digit keyed wrong). They are reported rather than corrected - guessing the intended
    value would be fabricating data.
    """
    bad = [
        row for row in conn.execute(
            "SELECT site_id, site_code, site_name, latitude, longitude FROM sites "
            "WHERE latitude IS NOT NULL AND longitude IS NOT NULL"
        ).fetchall()
        if not site_registry.coords_in_study_area(row[3], row[4])
    ]
    if bad:
        print(f"  [finalize] {len(bad)} site(s) with coordinates outside the study area "
              f"(likely source typos, left as-is):")
        for site_id, code, name, lat, lon in bad:
            print(f"      site {site_id} [{code or 'no code'}] {name!r} -> ({lat}, {lon})")
    return bad


def print_summary(conn: sqlite3.Connection) -> None:
    c = conn.cursor()
    print("\n" + "=" * 60)
    print("DATABASE INJECTION COMPLETE")
    print("=" * 60)
    for table, desc in [("sites", "Unique locations"), ("site_aliases", "Registry aliases"), ("samples", "Sample visits"), ("field_results", "Field measurements"), ("labs", "Laboratories"), ("lab_submissions", "Lab submissions"), ("lab_results", "Analyte results")]:
        c.execute(f"SELECT COUNT(*) FROM {table}")
        print(f"  {table:20} {c.fetchone()[0]:6} rows  ({desc})")
    c.execute("SELECT COUNT(*) FROM sites WHERE site_code IS NOT NULL")
    coded = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM sites WHERE unresolved = 1")
    unresolved = c.fetchone()[0]
    print(f"  {'sites (resolution)':20} {coded:6} coded / {unresolved} unresolved")


def main() -> None:
    if len(sys.argv) < 4:
        print("Usage: python sql_injector.py <extractor_name> <input.xlsx> <output.db>")
        sys.exit(1)
    spec = load_extractor_spec(sys.argv[1])
    inject_dataframe_to_db(spec, sys.argv[2], sys.argv[3])


if __name__ == "__main__":
    main()
