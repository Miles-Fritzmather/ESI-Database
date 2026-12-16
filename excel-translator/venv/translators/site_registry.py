"""Canonical site registry: load the authoritative site-name workbook, seed it into a
database, and resolve raw site names to canonical site ids.

The registry is the source of truth for site identity. Each canonical site has a
``site_code`` (``<TLA>-<#>`` e.g. ``WAC-6``), coordinates, a watershed, notes, and a list
of alternative names (aliases). Raw data uses many different labels for the same physical
site; :func:`resolve_site` maps an incoming (name, watershed) to the canonical site via
normalized-exact matching against the alias table.

This module deliberately has no dependency on ``sql_injector`` to avoid an import cycle
(``sql_injector`` calls :func:`resolve_site` during row insertion).
"""

from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd  # type: ignore


# The authoritative registry workbook for the Watersheds database lives at the repo root,
# a sibling of the venv/ project directory.
WATERSHEDS_REGISTRY_PATH = (
    Path(__file__).resolve().parents[2] / "references" / "SIteNames_AustinWatersheds.xlsx"
)


# --------------------------------------------------------------------------------------
# Watershed canonicalization
# --------------------------------------------------------------------------------------

# Three-letter acronym used as the site-code prefix for each watershed.
TLA_BY_WATERSHED = {
    "Waller Creek": "WAC",
    "Slaughter Creek": "SLC",
    "Williamson Creek": "WIC",
    "Onion Creek": "ONC",
    "Shoal Creek": "SHC",
    "Barton Creek": "BAC",
    "Bull Creek": "BUC",
    "Boggy Creek": "BOG",
}

# Fold the many watershed spellings that appear in raw data / registry rows onto a single
# canonical watershed name (the key used in the ``sites.watershed`` column). Keys are
# normalized with :func:`normalize_name`. Every real creek's canonical name ends in "Creek";
# genuine non-creek water bodies (rivers, reservoirs) keep their proper names.
#
# Sub-basins fold into their parent: the reservoirs along the Colorado, the north/south forks
# of Onion Creek, and the Mirasol Springs sub-basins that roll up to the Hill Country.
_WATERSHED_ALIASES_RAW = {
    "Barton Creek": ["Barton", "Barton Creek", "BAC"],
    "Boggy Creek": ["Boggy", "Boggy Creek", "BOG"],
    "Bull Creek": ["Bull", "Bull Creek", "BUC", "West Bull", "West Bull Creek"],
    # Lake Austin, Lake Travis and Town Lake are impounded reaches of one river.
    "Colorado River": ["Colorado", "Colorado River",
                       "Lake Austin", "Lake Travis", "Town Lake"],
    "Harper's Branch": ["Harper's Branch", "Harpers Branch"],
    # Mirasol Springs records a finer sub-basin per sample; all of them are Hill Country.
    "Hill Country": ["Hill Country",
                     "Deadmans Hole", "Deadman's Hole",
                     "East MT", "West MT",
                     "Elder Creek",
                     "Lower Trinity", "Middle Trinity", "Upper Trinity",
                     "Lower and Middle Trinity",
                     "Pedernales", "Pedernales River",
                     "Roy Creek North", "Roy Creek South"],
    "Little Bee Creek": ["Little Bee", "Little Bee Creek"],
    "Little Walnut Creek": ["Walnut", "Walnut Creek", "Little Walnut", "Little Walnut Creek"],
    "Llano River": ["Llano", "Llano River"],
    # North/South Onion are forks of the same watershed, not separate ones.
    "Onion Creek": ["Onion", "Onion Creek", "ONC", "Libbing / ONC", "Libbing ONC", "Libbing",
                    "North Onion", "N Onion", "North Onion Creek", "N Onion Creek",
                    "South Onion", "S Onion", "South Onion Creek", "S Onion Creek"],
    "Shoal Creek": ["Shoal", "Shoal Creek", "SHC"],
    "Slaughter Creek": ["Slaughter", "Slaughter Creek", "SLC"],
    "Waller Creek": ["Waller", "Waller Creek", "WAC"],
    "Williamson Creek": ["Williamson", "Williamson Creek", "WIC"],
}

WATERSHED_ALIASES: dict[str, str] = {}
for _canon, _aliases in _WATERSHED_ALIASES_RAW.items():
    for _a in _aliases:
        WATERSHED_ALIASES[re.sub(r"[^a-z0-9]+", " ", str(_a).lower()).strip()] = _canon


def normalize_watershed(value) -> str | None:
    """Canonical watershed name for a raw watershed string, or ``None`` if unrecognized."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    key = re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()
    if not key:
        return None
    return WATERSHED_ALIASES.get(key)


# --------------------------------------------------------------------------------------
# Name & coordinate normalization
# --------------------------------------------------------------------------------------

_NUMBER_ONLY_RE = re.compile(r"^\d+$")


def is_number_only(normalized: str) -> bool:
    """True for names that are purely digits (e.g. ``101``, ``42``). These are not valid
    alternate site names and must never be stored as aliases."""
    return bool(_NUMBER_ONLY_RE.match(normalized))


_NUMERIC_LABEL_RE = re.compile(r"^\d+(\.0+)?$")


def is_numeric_label(value: object) -> bool:
    """True for Excel sequence IDs that are not real site classifications (``45``, ``45.0``)."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return False
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return value >= 0
    if isinstance(value, float):
        return math.isfinite(value) and value >= 0 and value == int(value)
    return bool(_NUMERIC_LABEL_RE.match(str(value).strip()))


def is_valid_code(code) -> bool:
    """A valid site code is non-empty and contains at least one letter (every real
    SiteNames code does, e.g. ``WAC-6``, ``MW-12``, ``GWTP``). Rejects placeholders like
    ``-`` and purely numeric labels."""
    if code is None:
        return False
    s = str(code).strip()
    return bool(s) and bool(re.search(r"[A-Za-z]", s))


def normalize_name(value) -> str:
    """Case-insensitive comparison key for a site name/alias.

    Names are compared exactly as written apart from letter case and surrounding
    whitespace: NO characters are substituted or removed, so ``Ave. G``, ``WAC-6.1P`` and
    ``1st St. Bridge`` keep their punctuation. Used identically when storing aliases and when
    resolving, so both sides always compare on the same basis.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip().lower()


def parse_coord(value, axis: str) -> float | None:
    """Parse the registry's many coordinate formats into signed decimal degrees.

    Handles signed decimals (``-97.75``), ``Long W`` positive decimals, trailing hemisphere
    letters (``98.12257W``), and DMS variants (``30°20'12.54"``, ``30 14 47.20``,
    ``097 47'09" W``). All sites are in the northern/western hemisphere, so the sign is set
    from ``axis``: latitude is positive, longitude is negative.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None

    if isinstance(value, (int, float)):
        mag = abs(float(value))
    else:
        s = str(value).strip()
        if not s:
            return None
        # Drop a single trailing hemisphere letter (N/S/E/W).
        s = re.sub(r"\s*[NSEWnsew]\s*$", "", s).strip()
        # Turn DMS symbols into separators, then pull out the numbers.
        t = re.sub(r"[°ºoO'\"′″]", " ", s)
        parts = re.findall(r"-?\d+\.?\d*", t)
        if not parts:
            return None
        if len(parts) == 1:
            mag = abs(float(parts[0]))
        else:
            deg = abs(float(parts[0]))
            minutes = float(parts[1]) if len(parts) > 1 else 0.0
            seconds = float(parts[2]) if len(parts) > 2 else 0.0
            mag = deg + minutes / 60.0 + seconds / 3600.0

    if math.isnan(mag):
        return None
    return mag if axis == "lat" else -mag


def normalize_coord(value, axis: str) -> float | None:
    """Force an already-numeric coordinate onto the project's hemisphere convention.

    Every site in this database is in central Texas, so latitude is positive and longitude
    negative - the same assumption :func:`parse_coord` makes for registry values. Source
    spreadsheets are inconsistent: many record longitude as an unsigned "Long W" magnitude
    (``98.1893``), which lands the site in Tibet and makes it invisible to
    :func:`resolve_by_coords`. Applying this on the data side keeps both sides comparable.
    """
    if value is None:
        return None
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(v):
        return None
    return abs(v) if axis == "lat" else -abs(v)


# Bounding box for the study area (central Texas, generously padded). Coordinates outside it
# survive into the database but are reported, since they are source typos that a sign flip
# cannot fix (e.g. a longitude keyed as 90.78 instead of 97.78).
STUDY_AREA_BBOX = (29.0, 32.0, -99.5, -96.5)  # lat_min, lat_max, lon_min, lon_max


def coords_in_study_area(lat, lon) -> bool:
    """True if ``(lat, lon)`` falls inside :data:`STUDY_AREA_BBOX`. Missing coords count as
    fine (nothing to check)."""
    if lat is None or lon is None:
        return True
    lat_min, lat_max, lon_min, lon_max = STUDY_AREA_BBOX
    return lat_min <= float(lat) <= lat_max and lon_min <= float(lon) <= lon_max


# --------------------------------------------------------------------------------------
# Registry records + per-sheet parsing
# --------------------------------------------------------------------------------------

@dataclass
class SiteRecord:
    site_code: str | None
    site_name: str
    latitude: float | None
    longitude: float | None
    watershed: str | None
    notes: str | None
    description: str | None = None
    classification: str | None = None
    aliases: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SheetConfig:
    """Positional column layout for one registry sheet (read with ``header=None``)."""
    watershed: str | None          # fixed watershed, or None to read per-row
    code_col: int | None
    lat_col: int | None
    lon_col: int | None
    desc_col: int | None
    notes_col: int | None
    alias_cols: tuple[int, ...]
    watershed_col: int | None = None   # per-row watershed (Christian/others)
    class_col: int | None = None       # "Site Classification" column (category/medium)
    force_uncoded: bool = False        # ignore code_col; site_code stays NULL (Walnut)
    require_code: bool = False         # skip rows without a code (Christian)


# Column layouts derived from the workbook. Standard creek sheets share the shape
# SiteCode, Lat N, Long W, Classification, Description, SiteName1..N, Notes.
SHEET_CONFIGS: dict[str, SheetConfig] = {
    "Waller": SheetConfig("Waller", 0, 1, 2, 4, 18, tuple([0, 4] + list(range(5, 18))), class_col=3),
    "Slaughter": SheetConfig("Slaughter", 0, 1, 2, 4, 9, (0, 4, 5, 6, 7, 8), class_col=3),
    "Williamson": SheetConfig("Williamson", 0, 1, 2, 4, 9, (0, 4, 5, 6, 7, 8), class_col=3),
    "Onion": SheetConfig("Onion", 0, 1, 2, 4, 14, tuple([0, 4] + list(range(5, 14))), class_col=3),
    "Shoal": SheetConfig("Shoal", 0, 1, 2, 4, 18, tuple([0, 4] + list(range(5, 18))), class_col=3),
    "Barton": SheetConfig("Barton", 0, 1, 2, 4, 9, (0, 4, 5, 6, 7, 8), class_col=3),
    # Bull swaps Description (col 3) and Classification (col 4); col 14 holds "Site N -" names.
    "Bull": SheetConfig("Bull", 0, 1, 2, 3, 9, (0, 5, 6, 7, 8, 14), class_col=4),
    # Boggy: Site ID, Full name, Site Name (on samples), Site Name (maps), Lat, Lon, Coords, Notes
    "Boggy": SheetConfig("Boggy", 0, 4, 5, 1, 7, (0, 1, 2, 3)),
    # Walnut: codes "to be decided" -> uncoded; names in SiteName1/2.
    "Walnut": SheetConfig("Walnut", None, 1, 2, 4, 18, tuple(range(5, 18)), class_col=3, force_uncoded=True),
    # Christian & others carry a per-row Watershed column.
    "Christian": SheetConfig(None, 1, 2, 3, 4, 5, (1, 4), watershed_col=0, require_code=True),
    "others": SheetConfig(None, 1, 2, 3, 5, 10, (1, 5, 6, 7, 8, 9), watershed_col=0, class_col=4),
}


def _cell(row, idx: int | None):
    if idx is None:
        return None
    val = row.iloc[idx] if idx < len(row) else None
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return None
    if isinstance(val, str):
        val = val.strip()
        return val or None
    return val


def _sheet_classifications(df: pd.DataFrame, cfg: SheetConfig) -> set[str]:
    """Normalized ``Site Classification`` values present in a sheet. A Description equal to one
    of these is a category (e.g. "Municipal Supply Water", "Soil"), not a real site name."""
    if cfg.class_col is None:
        return set()
    out: set[str] = set()
    for _, row in df.iloc[1:].iterrows():
        raw = _cell(row, cfg.class_col)
        if is_numeric_label(raw):
            continue
        na = normalize_name(raw)
        if na:
            out.add(na)
    return out


def _desc_code_counts(df: pd.DataFrame, cfg: SheetConfig) -> dict[str, set[str]]:
    """Map each normalized Description to the set of distinct valid site codes that carry it.
    A description shared by more than one code is a generic category smeared across many real
    sites (the "Municipal Supply Water x25" problem), not a name unique to one site."""
    out: dict[str, set[str]] = {}
    for _, row in df.iloc[1:].iterrows():
        code = None if cfg.force_uncoded else _cell(row, cfg.code_col)
        code = str(code).strip() if code is not None else None
        if not is_valid_code(code):
            continue
        nd = normalize_name(_cell(row, cfg.desc_col))
        if nd:
            out.setdefault(nd, set()).add(code)
    return out


def _parse_sheet(df: pd.DataFrame, cfg: SheetConfig,
                 known_classifications: set[str] | None = None,
                 desc_codes: dict[str, set[str]] | None = None) -> list[SiteRecord]:
    known_classifications = known_classifications or set()
    sheet_classifications = _sheet_classifications(df, cfg)
    # Prefer the workbook-wide description->codes map (catches a category smeared across
    # several sheets, e.g. "Unirrigated Soil ..." in both Waller and Shoal); fall back to this
    # sheet only when parsed standalone.
    if desc_codes is None:
        desc_codes = _desc_code_counts(df, cfg)

    records: list[SiteRecord] = []
    for _, row in df.iloc[1:].iterrows():  # row 0 is the header
        code = None if cfg.force_uncoded else _cell(row, cfg.code_col)
        code = str(code).strip() if code is not None else None
        if not is_valid_code(code):
            code = None  # placeholder/invalid codes are treated as "no code yet"

        # The Description column is a human description of the site, NOT an alternate name:
        # it is stored in its own ``description`` field and deliberately excluded from aliases.
        desc = _cell(row, cfg.desc_col)
        aliases_raw = [_cell(row, i) for i in cfg.alias_cols if i != cfg.desc_col]
        aliases = [str(a).strip() for a in aliases_raw if a is not None and str(a).strip()]

        if cfg.require_code and not code:
            continue
        # Skip section-header / blank rows: nothing usable to identify a site.
        if not code and not desc and not aliases:
            continue
        # A code-only row with no description/aliases/coords is a header note, not a site.
        lat = parse_coord(_cell(row, cfg.lat_col), "lat")
        lon = parse_coord(_cell(row, cfg.lon_col), "lon")
        if code and not desc and not aliases_has_more(aliases, code) and lat is None and lon is None:
            continue

        classification = _cell(row, cfg.class_col)
        # Bull (and similar sheets) put a sequential map ID in the Classification column
        # (1, 45, ...) and the real category ("Tributaries", "Bedrock") in Description.
        # A number is not a classification.
        if is_numeric_label(classification):
            classification = None
        if cfg.watershed_col is not None:
            raw_ws = _cell(row, cfg.watershed_col)
            watershed = normalize_watershed(raw_ws)
            # A per-row "watershed" that is not a real watershed is a category/agency value
            # (e.g. "Municipal Waste Water" on a treatment plant). Drop it from watershed;
            # keep it as the classification when there is no dedicated classification value.
            if watershed is None and raw_ws and classification is None:
                classification = raw_ws
        else:
            watershed = normalize_watershed(cfg.watershed) or cfg.watershed

        # Choose the DISPLAY name. A Description is a real site name unless it is a generic
        # category - either it matches a known Site Classification value, or the same
        # description is shared by several distinct codes. In that case fall back to the best
        # specific alias (a SiteName that is not the code), then the code itself. The generic
        # description is preserved as the classification instead of the name.
        nd = normalize_name(desc) if desc else ""
        desc_generic = bool(nd) and (
            nd in known_classifications
            or nd in sheet_classifications
            or len(desc_codes.get(nd, set())) > 1
        )
        real_names = [a for a in aliases
                      if a != code and not is_numeric_label(a)]
        if desc and not desc_generic and not is_numeric_label(desc):
            display = desc
        elif real_names:
            display = real_names[0]
        elif code:
            display = code
        else:
            display = desc or (aliases[0] if aliases else "Unknown Site")
        if desc_generic and classification is None:
            classification = desc

        # Ensure the code is always an alias too. The description is NOT added as an alias.
        all_aliases = list(dict.fromkeys(  # de-dup, preserve order
            [a for a in ([code] if code else []) + aliases if a]
        ))
        records.append(
            SiteRecord(
                site_code=code or None,
                site_name=str(display),
                latitude=lat,
                longitude=lon,
                watershed=watershed,
                notes=_cell(row, cfg.notes_col),
                description=str(desc).strip() if desc is not None else None,
                classification=str(classification).strip() if classification is not None else None,
                aliases=all_aliases,
            )
        )
    return records


def aliases_has_more(aliases: list[str], code: str | None) -> bool:
    """True if there is an alias distinct from the code itself."""
    return any(a != code for a in aliases)


def load_registry_workbook(path: str | Path = WATERSHEDS_REGISTRY_PATH) -> list[SiteRecord]:
    """Parse every configured sheet of the registry workbook into :class:`SiteRecord`\\ s."""
    path = Path(path)
    xl = pd.ExcelFile(path)
    frames: list[tuple[pd.DataFrame, SheetConfig]] = []
    known_classifications: set[str] = set()
    desc_codes: dict[str, set[str]] = {}
    for sheet, cfg in SHEET_CONFIGS.items():
        if sheet not in xl.sheet_names:
            continue
        df = pd.read_excel(path, sheet_name=sheet, header=None)
        frames.append((df, cfg))
        known_classifications |= _sheet_classifications(df, cfg)
        for nd, codes in _desc_code_counts(df, cfg).items():
            desc_codes.setdefault(nd, set()).update(codes)
    records: list[SiteRecord] = []
    for df, cfg in frames:
        records.extend(_parse_sheet(df, cfg, known_classifications, desc_codes))
    return records


# --------------------------------------------------------------------------------------
# Seeding & resolution
# --------------------------------------------------------------------------------------

def seed_registry(conn: sqlite3.Connection, records: list[SiteRecord] | None = None,
                  path: str | Path = WATERSHEDS_REGISTRY_PATH) -> dict[str, int]:
    """Insert canonical sites and their aliases into an already-schema'd database.

    Every canonical site must have a valid, unique ``site_code``. Registry rows without a
    code are **not** seeded as sites (they are reported separately as sites still needing a
    code). Sites are keyed by ``site_code``, so duplicate rows (e.g. the many MW-12 repeats
    in the Christian sheet) merge into one site with the union of their aliases. Number-only
    names (``101``, ``42``, ...) are never stored as aliases.
    """
    if records is None:
        records = load_registry_workbook(path)

    c = conn.cursor()
    sites_added = 0
    aliases_added = 0
    descriptions_added = 0
    skipped_uncoded = 0
    for rec in records:
        if not rec.site_code:
            skipped_uncoded += 1
            continue
        c.execute("SELECT site_id FROM sites WHERE site_code = ?", (rec.site_code,))
        found = c.fetchone()
        if found:
            site_id = int(found[0])
            # A site_code appearing on several sheets merges into one site; backfill the
            # classification from a later row if the first one left it blank.
            if rec.classification:
                c.execute(
                    "UPDATE sites SET classification = ? WHERE site_id = ? AND "
                    "(classification IS NULL OR classification = '')",
                    (rec.classification, site_id),
                )
        else:
            c.execute(
                "INSERT INTO sites (site_code, site_name, latitude, longitude, watershed, notes, description, classification, unresolved) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)",
                (rec.site_code, rec.site_name, rec.latitude, rec.longitude, rec.watershed, rec.notes, rec.description, rec.classification),
            )
            site_id = int(c.lastrowid)
            sites_added += 1
        # Record this row's description separately from the aliases. A site_code that appears
        # on several sheets is merged into one site, so only the first description reaches
        # sites.description - but the data labels samples with any of them, so all are kept.
        nd = normalize_name(rec.description)
        if nd and not is_number_only(nd):
            c.execute(
                "INSERT OR IGNORE INTO site_descriptions (site_id, description, normalized_description) "
                "VALUES (?, ?, ?)",
                (site_id, str(rec.description), nd),
            )
            descriptions_added += c.rowcount if c.rowcount > 0 else 0
        for alias in rec.aliases:
            na = normalize_name(alias)
            if not na or is_number_only(na):
                continue
            c.execute(
                "INSERT OR IGNORE INTO site_aliases (site_id, alias, normalized_alias) VALUES (?, ?, ?)",
                (site_id, str(alias), na),
            )
            aliases_added += c.rowcount if c.rowcount > 0 else 0

    # Record alternate code spellings (CODE_ALIASES) as aliases of their canonical site, so
    # the equivalence is visible in the alias table (e.g. WAC-8 as an alternate of WAC-8P).
    for raw, canonical in CODE_ALIASES.items():
        row = c.execute("SELECT site_id FROM sites WHERE site_code = ?", (canonical,)).fetchone()
        if row is None:
            continue
        na = normalize_name(raw)
        c.execute(
            "INSERT OR IGNORE INTO site_aliases (site_id, alias, normalized_alias) VALUES (?, ?, ?)",
            (int(row[0]), str(raw), na),
        )
        aliases_added += c.rowcount if c.rowcount > 0 else 0

    conn.commit()
    return {"sites_added": sites_added, "aliases_added": aliases_added,
            "descriptions_added": descriptions_added, "skipped_uncoded": skipped_uncoded}


# --------------------------------------------------------------------------------------
# Code- and coordinate-based resolution
# --------------------------------------------------------------------------------------

def _norm_code(code) -> str:
    """Punctuation-insensitive code key: lowercase, alphanumerics only.
    ``BUC-1`` -> ``buc1``; ``ONC 20.2`` -> ``onc202``; ``OC-15`` -> ``oc15``."""
    return re.sub(r"[^a-z0-9]", "", str(code).lower())


def _loose_code(code) -> str:
    """As :func:`_norm_code` but also drops a trailing ``t`` (Bull tributary suffix):
    ``BUC7T`` -> ``buc7`` so the data's ``BUC-7`` can reach it."""
    n = _norm_code(code)
    return n[:-1] if n.endswith("t") else n


# id(conn) -> (conn, (exact, by_norm, by_loose)). The conn is held to guard against id reuse
# after a prior connection is garbage-collected. sqlite3.Connection supports neither custom
# attributes nor weak references, so this plain dict is the caching mechanism.
_CODE_INDEX_CACHE: dict[int, tuple] = {}


def _seeded_code_index(conn: sqlite3.Connection):
    """(exact, by_norm, by_loose) maps of every seeded ``site_code`` -> site_id.

    Cached per-connection: the registry is seeded before injection and no new *coded* sites
    are created during injection, so the index is stable for the connection's lifetime.
    """
    entry = _CODE_INDEX_CACHE.get(id(conn))
    if entry is not None and entry[0] is conn:
        return entry[1]
    exact: dict[str, int] = {}
    by_norm: dict[str, int] = {}
    by_loose: dict[str, list[int]] = {}
    for site_id, code in conn.execute(
        "SELECT site_id, site_code FROM sites WHERE site_code IS NOT NULL"
    ).fetchall():
        exact[str(code)] = int(site_id)
        by_norm.setdefault(_norm_code(code), int(site_id))
        by_loose.setdefault(_loose_code(code), []).append(int(site_id))
    cache = (exact, by_norm, by_loose)
    _CODE_INDEX_CACHE[id(conn)] = (conn, cache)
    return cache


# Data-side codes that are alternate spellings of a canonical registry code but don't reduce
# to it via the format folds. Keyed here by their raw form; matched normalized. Extend as new
# equivalences are confirmed. (WAC-8 and WAC-8P are the same storm drain downstream of 15th.)
CODE_ALIASES = {
    "WAC-8": "WAC-8P",
}
_CODE_ALIASES_NORM = {_norm_code(k): v for k, v in CODE_ALIASES.items()}


def resolve_code(conn: sqlite3.Connection, raw_code) -> int | None:
    """Resolve a raw site code from a source spreadsheet to a canonical site_id.

    Applies the format folds documented in ``reconcile_report.py``: exact, punctuation-
    insensitive (``BUC-1``=``BUC1``, ``ONC 20.2`` space->hyphen), trailing-``T`` for Bull
    tributaries (``BUC-7``=``BUC7T``), and ``OC``->``ONC`` for Onion (``OC-15``=``ONC-15``).
    Returns ``None`` if the code is blank or matches no registry code (near-miss sub-locations
    like ``ONC 20.2`` intentionally stay unresolved so they are flagged, not mis-merged).
    """
    if raw_code is None or (isinstance(raw_code, float) and pd.isna(raw_code)):
        return None
    raw = str(raw_code).strip()
    if not raw or raw in ("-", "nan"):
        return None
    exact, by_norm, by_loose = _seeded_code_index(conn)
    if raw in exact:
        return exact[raw]

    alias_target = _CODE_ALIASES_NORM.get(_norm_code(raw))
    if alias_target is not None:
        tid = exact.get(alias_target)
        if tid is None:
            tid = by_norm.get(_norm_code(alias_target))
        if tid is not None:
            return tid

    norm_candidates = [_norm_code(raw)]
    m = re.match(r"(?i)^OC[-\s]?(\d.*)$", raw)  # OC-15 / OC 15 -> ONC-15
    if m:
        norm_candidates.append(_norm_code("ONC" + m.group(1)))

    for cand in norm_candidates:
        if cand in by_norm:
            return by_norm[cand]
    for cand in norm_candidates:  # trailing-T fold, only when unambiguous
        lc = cand[:-1] if cand.endswith("t") else cand
        hits = by_loose.get(lc)
        if hits and len(set(hits)) == 1:
            return hits[0]
    return None


def resolve_by_coords(conn: sqlite3.Connection, lat, lon, tol: float = 5e-4) -> int | None:
    """Resolve to a canonical (coded) site whose coordinates match within ``tol`` degrees
    (~55 m). Last resort for sources with no site code but exact coordinates (Boggy Creek,
    whose lat/lon match the registry ``BOG-*`` rows to 5 decimals).

    Coordinates are a *weak* identifier: co-located sites routinely share them (a creek site,
    its storm drain, and the soil/bedrock samples taken there all carry one lat/lon - 66 such
    pairs exist in the registry). So a match is only accepted when exactly one coded site is
    within ``tol``; anything more is ambiguous and returns ``None`` rather than merging a
    sample onto the wrong medium.
    """
    if lat is None or lon is None:
        return None
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if math.isnan(lat) or math.isnan(lon):
        return None
    hits = {
        int(site_id)
        for site_id, la, lo in conn.execute(
            "SELECT site_id, latitude, longitude FROM sites "
            "WHERE site_code IS NOT NULL AND latitude IS NOT NULL AND longitude IS NOT NULL"
        ).fetchall()
        if abs(float(la) - lat) <= tol and abs(float(lo) - lon) <= tol
    }
    return hits.pop() if len(hits) == 1 else None


def _name_matches(conn: sqlite3.Connection, na: str) -> list[tuple[int, str | None]]:
    """``(site_id, watershed)`` for every coded registry site that goes by the normalized
    name ``na`` - matching its aliases, its registry descriptions, or its ``site_name``.

    Descriptions are deliberately not stored in ``site_aliases`` (they are prose about the
    site, not alternate names), but raw data files label samples with exactly that prose, so
    resolution must still see them - hence the ``site_descriptions`` table. Uncoded sites are
    excluded: those are the unresolved rows created during injection, and indexing them would
    let one unresolved row "claim" the next, or make a genuine registry name look ambiguous.
    """
    out: dict[int, str | None] = {}
    # Aliases and descriptions go through their normalized-value indexes.
    for sql in (
        "SELECT DISTINCT a.site_id, s.watershed FROM site_aliases a "
        "JOIN sites s ON a.site_id = s.site_id WHERE a.normalized_alias = ?",
        "SELECT DISTINCT d.site_id, s.watershed FROM site_descriptions d "
        "JOIN sites s ON d.site_id = s.site_id WHERE d.normalized_description = ?",
    ):
        for site_id, watershed in conn.execute(sql, (na,)).fetchall():
            out[int(site_id)] = watershed
    # site_name is normalized in Python so both sides use exactly the same casefolding as
    # when aliases were stored. This also covers coded sites created outside seed_registry
    # (the Mirasol/Lucy extra_builders), which insert sites without an alias row.
    for site_id, name, watershed in conn.execute(
        "SELECT site_id, site_name, watershed FROM sites WHERE site_code IS NOT NULL"
    ).fetchall():
        if normalize_name(name) == na:
            out[int(site_id)] = watershed
    return list(out.items())


def resolve_site(conn: sqlite3.Connection, raw_name, watershed=None) -> int | None:
    """Return the canonical ``site_id`` for a raw site name, or ``None`` if unresolvable.

    Matching is normalized-exact against every name a coded registry site goes by (aliases,
    ``site_name`` and ``description`` - see :func:`_name_matches`). It first restricts to the
    mapped watershed; if the watershed is unknown or yields nothing, it falls back to a
    database-wide lookup and accepts the match only if exactly one site has that name
    (avoiding wrong merges on names shared across watersheds, e.g. the many sites literally
    described as "Soil" or "Municipal Supply Water").
    """
    na = normalize_name(raw_name)
    if not na or is_number_only(na):
        return None

    matches = _name_matches(conn, na)
    ws = normalize_watershed(watershed)
    if ws:
        scoped = [sid for sid, site_ws in matches if site_ws == ws]
        if len(scoped) == 1:
            return scoped[0]
        if len(scoped) > 1:
            return None  # ambiguous within the watershed; do not guess

    return matches[0][0] if len(matches) == 1 else None
