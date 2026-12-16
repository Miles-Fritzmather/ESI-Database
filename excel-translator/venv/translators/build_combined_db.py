#!/usr/bin/env python3
"""Build one combined SQLite database from every Watersheds input.

This is the legacy single-file path (``outputs/combined_all.db``). Jobs and the site-name
registry are sourced from ``extractors/watersheds`` so there is one source of truth shared
with ``build_databases.py``. For per-database builds (Watersheds, Caves, ...) use
``build_databases.py`` instead.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

# Allow `python build_combined_db.py` from repo root or translators dir
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from extractors import watersheds  # noqa: E402
from site_registry import seed_registry  # noqa: E402
from sql_injector import create_schema, finalize_database, inject_dataframe_to_db, load_extractor_spec  # noqa: E402


def _inputs() -> Path:
    return (HERE / "../inputs/Watersheds").resolve()


def default_jobs() -> list[tuple[str, Path]]:
    """(extractor key, input path) pairs for the Watersheds database, from its FILE_MAP.
    Excludes keys in ``watersheds.EXCLUDED_KEYS`` (kept in code, not injected)."""
    base = _inputs()
    return [(key, base / filename) for filename, key in watersheds.FILE_MAP.items()
            if key not in watersheds.EXCLUDED_KEYS]


def seed_watersheds_registry(conn: sqlite3.Connection) -> None:
    """Seed the Watersheds site-name registry so name resolution works during injection,
    then run the database's extra build steps (Mirasol site seeding, AC side table)."""
    if watersheds.REGISTRY_PATH:
        stats = seed_registry(conn, path=watersheds.REGISTRY_PATH)
        print(f"  Seeded registry: {stats['sites_added']} sites, {stats['aliases_added']} aliases")
    for builder in watersheds.EXTRA_BUILDERS:
        builder(conn, _inputs())


def build_combined_db(output_db: Path, jobs: list[tuple[str, Path]] | None = None) -> None:
    jobs = jobs or default_jobs()
    output_db.parent.mkdir(parents=True, exist_ok=True)
    if output_db.exists():
        output_db.unlink()

    # Seed the registry once up front so every injected row can resolve to a canonical site.
    conn = sqlite3.connect(str(output_db))
    create_schema(conn)
    seed_watersheds_registry(conn)
    conn.close()

    for extractor_name, xlsx in jobs:
        if not xlsx.exists():
            raise FileNotFoundError(f"Missing input for {extractor_name}: {xlsx}")
        spec = load_extractor_spec(extractor_name)
        inject_dataframe_to_db(spec, str(xlsx), str(output_db))

    conn = sqlite3.connect(str(output_db))
    finalize_database(conn)
    conn.close()


def main() -> None:
    p = argparse.ArgumentParser(description="Merge all Watersheds Excel inputs into one SQLite database.")
    p.add_argument(
        "output_db",
        nargs="?",
        default=str((HERE / "../outputs/combined_all.db").resolve()),
        help="Path to output SQLite file (default: venv/outputs/combined_all.db)",
    )
    args = p.parse_args()
    out = Path(args.output_db).resolve()
    build_combined_db(out)
    print(f"\nCombined database ready: {out}")


if __name__ == "__main__":
    main()
