"""Injection-side behavior: date sentinel handling and watershed canonicalization."""

from __future__ import annotations

import json
import sqlite3

import pandas as pd
import pytest

import sql_injector as si
from sql_injector import create_schema, parse_samplers, populate_database, REQUIRED_COLUMNS


def _row(**over):
    base = {c: None for c in REQUIRED_COLUMNS}
    base.update(over)
    return base


@pytest.fixture()
def conn():
    c = sqlite3.connect(":memory:")
    create_schema(c)
    yield c
    c.close()


def test_unknown_date_stored_as_null_with_flag(conn):
    df = pd.DataFrame([
        _row(site_name="Site A", watershed="Waller", sample_key="k-known",
             sample_datetime="2021-05-01T10:00:00"),
        _row(site_name="Site B", watershed="Waller", sample_key="k-unknown",
             sample_datetime=None),
    ])
    populate_database(conn, df)
    rows = dict(conn.execute(
        "SELECT sample_key, sample_datetime FROM samples").fetchall())
    assert rows["k-known"] == "2021-05-01T10:00:00"
    assert rows["k-unknown"] is None  # NULL, not the string "unknown"
    # The literal string sentinel must never reach the column.
    assert conn.execute(
        "SELECT COUNT(*) FROM samples WHERE sample_datetime = 'unknown'").fetchone()[0] == 0
    flag = conn.execute(
        "SELECT date_unknown FROM samples WHERE sample_key = 'k-unknown'").fetchone()[0]
    assert flag == 1


def test_unrecognized_watershed_dropped_to_null_and_reported(conn):
    si._UNRECOGNIZED_WATERSHEDS.clear()
    df = pd.DataFrame([
        _row(site_name="Real", watershed="Waller Creek", sample_key="k1"),
        _row(site_name="Junk", watershed="Municipal Waste Water", sample_key="k2"),
    ])
    populate_database(conn, df)
    ws = dict(conn.execute(
        "SELECT site_name, watershed FROM sites").fetchall())
    assert ws["Real"] == "Waller Creek"
    assert ws["Junk"] is None
    assert "Municipal Waste Water" in si._UNRECOGNIZED_WATERSHEDS
    si._UNRECOGNIZED_WATERSHEDS.clear()


def test_parse_samplers_splits_common_spreadsheet_forms():
    assert parse_samplers("VY, DB") == ["VY", "DB"]
    assert parse_samplers("Pagán, Siegel & Bahamón") == ["Pagán", "Siegel", "Bahamón"]
    assert parse_samplers("Mashal and David") == ["Mashal", "David"]
    assert parse_samplers("Lucy") == ["Lucy"]
    assert parse_samplers(["AJ", "WE"]) == ["AJ", "WE"]
    assert parse_samplers([None, "AJ", float("nan")]) == ["AJ"]
    assert parse_samplers(None) is None
    assert parse_samplers("") is None


def test_samplers_stored_as_json_list_on_samples(conn):
    df = pd.DataFrame([
        _row(site_name="Site A", watershed="Waller Creek", sample_key="k-people",
             sample_datetime="2021-05-01T10:00:00", samplers="sydney & david"),
        _row(site_name="Site B", watershed="Waller Creek", sample_key="k-none",
             sample_datetime="2021-05-02T10:00:00"),
    ])
    populate_database(conn, df)
    rows = dict(conn.execute("SELECT sample_key, samplers FROM samples").fetchall())
    assert json.loads(rows["k-people"]) == ["sydney", "david"]
    assert rows["k-none"] is None
