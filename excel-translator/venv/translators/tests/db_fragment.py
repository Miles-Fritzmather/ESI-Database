"""Helpers to clone SQLite tables for consistency checks."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_TABLES = ("sites", "samples", "field_results", "labs", "lab_submissions", "lab_results")


def clone_full_database(src_path: Path) -> sqlite3.Connection:
    src = sqlite3.connect(str(src_path))
    dst = sqlite3.connect(":memory:")
    src.backup(dst)
    src.close()
    return dst


def single_table_fragment(src_path: Path, table: str) -> sqlite3.Connection:
    if table not in SCHEMA_TABLES:
        raise ValueError(f"Unknown table {table}")
    mem = sqlite3.connect(":memory:")
    mem.execute("PRAGMA foreign_keys=OFF")
    mem.execute("ATTACH DATABASE ? AS src", (str(src_path),))
    mem.execute(f"CREATE TABLE {table} AS SELECT * FROM src.{table}")
    mem.execute("DETACH DATABASE src")
    mem.commit()
    return mem


def subset_fragment(src_path: Path, *tables: str) -> sqlite3.Connection:
    if not tables:
        raise ValueError("subset_fragment requires at least one table")
    for t in tables:
        if t not in SCHEMA_TABLES:
            raise ValueError(f"Unknown table {t}")
    mem = sqlite3.connect(":memory:")
    mem.execute("PRAGMA foreign_keys=OFF")
    mem.execute("ATTACH DATABASE ? AS src", (str(src_path),))
    for t in tables:
        mem.execute(f"CREATE TABLE {t} AS SELECT * FROM src.{t}")
    mem.execute("DETACH DATABASE src")
    mem.commit()
    return mem


def table_rowcount(conn: sqlite3.Connection, table: str) -> int:
    cur = conn.cursor()
    cur.execute(f"SELECT COUNT(*) FROM {table}")
    return int(cur.fetchone()[0])


def sum_lab_result_values(conn: sqlite3.Connection) -> float | None:
    cur = conn.cursor()
    cur.execute("SELECT SUM(value) FROM lab_results WHERE value IS NOT NULL")
    row = cur.fetchone()
    return None if row[0] is None else float(row[0])
