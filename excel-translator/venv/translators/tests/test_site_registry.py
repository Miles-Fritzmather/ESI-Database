"""Site-name registry: coordinate parsing, normalization, and name resolution."""

from __future__ import annotations

import sqlite3

import pytest

import site_registry as sr
from sql_injector import create_schema


def test_parse_coord_handles_mixed_formats():
    assert sr.parse_coord(-97.75, "lon") == pytest.approx(-97.75)
    assert sr.parse_coord("98.12257W", "lon") == pytest.approx(-98.12257, abs=1e-5)
    assert sr.parse_coord("30 15'37\" N", "lat") == pytest.approx(30.26028, abs=1e-4)
    assert sr.parse_coord("097 47'09\" W", "lon") == pytest.approx(-97.78583, abs=1e-4)
    assert sr.parse_coord("30.34919", "lat") == pytest.approx(30.34919)
    assert sr.parse_coord(None, "lat") is None


def test_is_numeric_label():
    assert sr.is_numeric_label(45) is True
    assert sr.is_numeric_label(45.0) is True
    assert sr.is_numeric_label("45") is True
    assert sr.is_numeric_label("45.0") is True
    assert sr.is_numeric_label("45.00") is True
    assert sr.is_numeric_label(1.5) is False
    assert sr.is_numeric_label("1.5") is False
    assert sr.is_numeric_label(True) is False
    assert sr.is_numeric_label(False) is False
    assert sr.is_numeric_label(float("nan")) is False
    assert sr.is_numeric_label("") is False
    assert sr.is_numeric_label("Bedrock") is False
    assert sr.is_numeric_label("wrong coordinates") is False
    assert sr.is_numeric_label(None) is False


def test_normalize_name_is_case_and_whitespace_only():
    # Case-insensitive + outer-whitespace trim ONLY; punctuation is preserved verbatim.
    assert sr.normalize_name("Shoal Crk Blvd and Claire Ave. Bridge") == "shoal crk blvd and claire ave. bridge"
    assert sr.normalize_name("WAC-6.1P") == "wac-6.1p"
    assert sr.normalize_name("  Shipe Park ") == "shipe park"


def test_normalize_watershed():
    # Every real creek's canonical name ends in "Creek"; short forms, TLAs and fork spellings
    # all fold onto it.
    assert sr.normalize_watershed("Waller") == "Waller Creek"
    assert sr.normalize_watershed("Waller Creek") == "Waller Creek"
    assert sr.normalize_watershed("WAC") == "Waller Creek"
    assert sr.normalize_watershed("West Bull") == "Bull Creek"
    assert sr.normalize_watershed("Libbing / ONC") == "Onion Creek"
    assert sr.normalize_watershed("N Onion") == "Onion Creek"
    assert sr.normalize_watershed("Nowhere") is None


@pytest.fixture(scope="module")
def seeded_conn():
    if not sr.WATERSHEDS_REGISTRY_PATH.exists():
        pytest.skip(f"registry workbook not found: {sr.WATERSHEDS_REGISTRY_PATH}")
    conn = sqlite3.connect(":memory:")
    create_schema(conn)
    stats = sr.seed_registry(conn)
    assert stats["sites_added"] > 100
    yield conn
    conn.close()


def _code(conn, site_id):
    return conn.execute("SELECT site_code FROM sites WHERE site_id = ?", (site_id,)).fetchone()[0]


@pytest.mark.parametrize(
    "raw_name, watershed, expected_code",
    [
        ("Shipe", "Waller Creek", "WAC-1"),
        ("Shipe Park", "Waller", "WAC-1"),
        ("WCKShipe", "Waller", "WAC-1"),
        ("Vineland", "Boggy Creek", "BOG-2"),
        ("Sky Ranch - Cliff Bend", "Onion", "ONC-13"),
    ],
)
def test_resolves_known_aliases(seeded_conn, raw_name, watershed, expected_code):
    site_id = sr.resolve_site(seeded_conn, raw_name, watershed)
    assert site_id is not None, f"{raw_name!r} did not resolve"
    assert _code(seeded_conn, site_id) == expected_code


def test_unknown_name_is_unresolved(seeded_conn):
    assert sr.resolve_site(seeded_conn, "Totally Nonexistent Place 9999", "Waller") is None


def test_resolution_works_without_watershed_when_globally_unique(seeded_conn):
    # WCKShipe is a unique alias, so it resolves even with no watershed hint.
    site_id = sr.resolve_site(seeded_conn, "WCKShipe", None)
    assert site_id is not None
    assert _code(seeded_conn, site_id) == "WAC-1"


def test_generic_description_is_not_used_as_display_name(seeded_conn):
    # The "Municipal Supply Water" category was smeared across ~25 distinct coded sites as a
    # display name. After the fix each keeps its own specific name (its code, since these have
    # no separate SiteName), and the category lives in the classification column instead.
    rows = seeded_conn.execute(
        "SELECT site_code, site_name FROM sites WHERE classification = 'Municipal Supply Water'"
    ).fetchall()
    assert len(rows) > 5, "expected many sites classified as Municipal Supply Water"
    names = [name for _code, name in rows]
    assert "Municipal Supply Water" not in names
    # Every one is distinctly named (no two share a display name).
    assert len(set(names)) == len(names)


def test_specific_description_is_kept_as_display_name(seeded_conn):
    # A genuine, site-unique description stays the display name (regression guard so the
    # generic-detection does not strip real names).
    row = seeded_conn.execute(
        "SELECT site_name FROM sites WHERE site_code = 'WAC-1'"
    ).fetchone()
    assert row is not None
    assert row[0] and row[0] != "WAC-1"


def test_bull_numeric_classification_is_not_stored_as_classification(seeded_conn):
    # Bull's Classification column is a sequential map id (45) for bedrock/tributary rows;
    # the real category lives in Description. Do not publish "45" as the classification.
    row = seeded_conn.execute(
        "SELECT site_name, description, classification FROM sites WHERE site_code = 'BUC-FP1'"
    ).fetchone()
    assert row is not None
    name, desc, classification = row
    assert name == "FP1"
    assert desc == "Bedrock"
    assert classification == "Bedrock"
    numeric = [
        c for (c,) in seeded_conn.execute(
            "SELECT classification FROM sites WHERE classification IS NOT NULL "
            "AND (site_code LIKE 'BUC%' OR watershed = 'Bull Creek')"
        )
        if sr.is_numeric_label(c)
    ]
    assert numeric == []


def test_all_seeded_watersheds_are_canonical(seeded_conn):
    # No junk watersheds (classification/agency strings) survive as watershed values.
    watersheds = {
        w for (w,) in seeded_conn.execute(
            "SELECT DISTINCT watershed FROM sites WHERE watershed IS NOT NULL"
        ).fetchall()
    }
    canonical = set(sr._WATERSHED_ALIASES_RAW.keys())
    assert watersheds <= canonical, f"unexpected watersheds: {watersheds - canonical}"
