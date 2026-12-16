#!/usr/bin/env python3
"""Build one SQLite database per input folder.

Each child folder of ``inputs/`` (``Watersheds``, ``Caves``, ...) is an independent database.
For every file in a folder, the matching scraper (see ``extractors/<db>/__init__.py``
``FILE_MAP``) parses it into the canonical dataframe and injects it into that folder's own
database at ``outputs/<db>/<db>.db``. If the database has a site-name registry, it is seeded
first so incoming site names resolve to canonical sites during injection.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from extractors import DATABASES, DatabaseSpec  # noqa: E402
from site_registry import seed_registry  # noqa: E402
from sql_injector import create_schema, finalize_database, inject_dataframe_to_db  # noqa: E402


def _inputs_root() -> Path:
    return (HERE / "../inputs").resolve()


def _outputs_root() -> Path:
    return (HERE / "../outputs").resolve()


def build_one_database(spec: DatabaseSpec, input_dir: Path, output_db: Path) -> None:
    print("\n" + "=" * 70)
    print(f"DATABASE: {spec.name}")
    print(f"  Inputs:  {input_dir}")
    print(f"  Output:  {output_db}")
    print("=" * 70)

    output_db.parent.mkdir(parents=True, exist_ok=True)
    if output_db.exists():
        output_db.unlink()

    # Schema + registry first, so name resolution works during injection.
    conn = sqlite3.connect(str(output_db))
    create_schema(conn)
    if spec.registry_path:
        print(f"\n[registry] Seeding site registry from {Path(spec.registry_path).name} ...")
        stats = seed_registry(conn, path=spec.registry_path)
        print(f"  Seeded {stats['sites_added']} sites, {stats['aliases_added']} aliases")
    for builder in spec.extra_builders:
        builder(conn, input_dir)
    conn.close()

    files = sorted(p for p in input_dir.iterdir() if p.is_file() and not p.name.startswith("~$"))
    if not files:
        print("\n  (no input files; empty database with schema only)")
        return

    for path in files:
        key = spec.file_map.get(path.name)
        if key is None:
            print(f"\n  [skip] No extractor mapped for '{path.name}' (add it to FILE_MAP)")
            continue
        if key in spec.excluded_keys:
            print(f"\n  [excluded] '{path.name}' ({key}) - not injected (see EXCLUDED_KEYS)")
            continue
        extractor = spec.extractors[key]
        print(f"\n--- {path.name} -> {key} ---")
        inject_dataframe_to_db(extractor, str(path), str(output_db))

    # After ALL files are injected, drop scraper-artifact orphan sites (0 samples).
    conn = sqlite3.connect(str(output_db))
    finalize_database(conn)
    conn.close()


def build_all(only: str | None = None) -> list[Path]:
    inputs_root = _inputs_root()
    outputs_root = _outputs_root()
    built: list[Path] = []

    for child in sorted(inputs_root.iterdir()):
        if not child.is_dir():
            continue
        if only and child.name.lower() != only.lower():
            continue
        spec = DATABASES.get(child.name)
        if spec is None:
            print(f"\n[skip] No DatabaseSpec registered for input folder '{child.name}' "
                  f"(add one in extractors/__init__.py)")
            continue
        output_db = outputs_root / child.name.lower() / f"{child.name.lower()}.db"
        build_one_database(spec, child, output_db)
        built.append(output_db)

    return built


def main() -> None:
    p = argparse.ArgumentParser(description="Build one SQLite database per inputs/ subfolder.")
    p.add_argument("--only", help="Build only this database (folder name, e.g. Watersheds)")
    args = p.parse_args()
    built = build_all(only=args.only)
    print("\n" + "=" * 70)
    print("ALL DATABASES BUILT")
    for db in built:
        print(f"  {db}")


if __name__ == "__main__":
    main()
