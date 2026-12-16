#!/usr/bin/env python3
"""Build a SQLite database from all inputs with duplicate sample visits removed."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

import pandas as pd  # type: ignore

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from build_combined_db import default_jobs, seed_watersheds_registry  # noqa: E402
from dedupe_canonical import dedupe_canonical_dataframe  # noqa: E402
from sql_injector import (  # noqa: E402
    _validate_canonical_dataframe,
    create_schema,
    create_views,
    finalize_database,
    load_extractor_spec,
    populate_database,
    print_summary,
)


def extract_all_jobs(jobs: list[tuple[str, Path]]) -> pd.DataFrame:
    frames: list[pd.DataFrame] = []
    for extractor_name, xlsx in jobs:
        if not xlsx.exists():
            raise FileNotFoundError(f"Missing input for {extractor_name}: {xlsx}")
        spec = load_extractor_spec(extractor_name)
        print(f"Extracting: {spec.name} ({xlsx.name})")
        df = spec.parse_excel(str(xlsx))
        _validate_canonical_dataframe(df)
        print(f"  {len(df)} canonical rows")
        frames.append(df)
    if not frames:
        raise ValueError("No input jobs to process")
    return pd.concat(frames, ignore_index=True)


def build_deduped_db(output_db: Path, jobs: list[tuple[str, Path]] | None = None) -> dict[str, int]:
    jobs = jobs or default_jobs()
    output_db.parent.mkdir(parents=True, exist_ok=True)
    if output_db.exists():
        output_db.unlink()

    print("\n[1/4] Extracting all sources into one canonical dataframe...")
    combined = extract_all_jobs(jobs)
    print(f"  Combined: {len(combined)} rows, {combined['sample_key'].nunique()} sample keys")

    print("\n[2/4] Removing duplicate visits (same spot, day, field + lab results)...")
    deduped, stats = dedupe_canonical_dataframe(combined)
    print(
        f"  Removed {stats['samples_removed']} duplicate sample(s) "
        f"({stats['rows_removed']} canonical rows)"
    )
    print(f"  Keeping {stats['samples_out']} sample(s), {stats['rows_out']} rows")

    print("\n[3/4] Writing unified schema...")
    conn = sqlite3.connect(str(output_db))
    create_schema(conn)
    seed_watersheds_registry(conn)
    populate_database(conn, deduped)
    finalize_database(conn)
    print("\n[4/4] Creating views...")
    create_views(conn)
    print_summary(conn)
    conn.close()
    return stats


def main() -> None:
    p = argparse.ArgumentParser(
        description=(
            "Merge Excel inputs into one SQLite DB, dropping duplicate visits defined as "
            "the same site (name + coordinates), calendar day, field measurements, and lab analyte panel."
        )
    )
    p.add_argument(
        "output_db",
        nargs="?",
        default=str((HERE / "../outputs/combined_deduped.db").resolve()),
        help="Output SQLite path (default: venv/outputs/combined_deduped.db)",
    )
    args = p.parse_args()
    out = Path(args.output_db).resolve()
    stats = build_deduped_db(out)
    print(f"\nDeduped database ready: {out}")
    print(
        f"Summary: {stats['samples_in']} samples in → {stats['samples_out']} kept "
        f"({stats['samples_removed']} duplicates removed)"
    )


if __name__ == "__main__":
    main()
