#!/usr/bin/env python3
"""Build SQLite DB with nearby sites merged and duplicate visits removed."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from build_combined_db import default_jobs, seed_watersheds_registry  # noqa: E402
from build_deduped_db import extract_all_jobs  # noqa: E402
from consolidate_sites import consolidate_sites_canonical  # noqa: E402
from dedupe_canonical import dedupe_canonical_dataframe  # noqa: E402
from sql_injector import create_schema, create_views, finalize_database, populate_database, print_summary  # noqa: E402


def build_consolidated_db(
    output_db: Path,
    jobs: list[tuple[str, Path]] | None = None,
    *,
    radius_feet: float = 10.0,
) -> dict[str, object]:
    jobs = jobs or default_jobs()
    output_db.parent.mkdir(parents=True, exist_ok=True)
    if output_db.exists():
        output_db.unlink()

    print("\n[1/6] Extracting all sources...")
    combined = extract_all_jobs(jobs)
    print(f"  {len(combined)} rows, {combined['sample_key'].nunique()} sample keys")

    print("\n[2/6] Dedupe pass 1 (before site consolidation)...")
    deduped1, dedupe1 = dedupe_canonical_dataframe(combined)
    print(
        f"  Removed {dedupe1['samples_removed']} sample(s), "
        f"{dedupe1['rows_removed']} row(s); {dedupe1['samples_out']} sample(s) remain"
    )

    print(f"\n[3/6] Consolidating sites within {radius_feet:g} feet...")
    consolidated, site_stats = consolidate_sites_canonical(deduped1, radius_feet=radius_feet)
    print(
        f"  Site identities: {site_stats['site_identities_in']} → {site_stats['site_identities_out']} "
        f"({site_stats['sites_collapsed']} collapsed); {site_stats['rows_updated']} row(s) rewritten"
    )

    print("\n[4/6] Dedupe pass 2 (after site consolidation)...")
    deduped2, dedupe2 = dedupe_canonical_dataframe(consolidated)
    print(
        f"  Removed {dedupe2['samples_removed']} additional sample(s), "
        f"{dedupe2['rows_removed']} row(s); {dedupe2['samples_out']} sample(s) remain"
    )

    print("\n[5/6] Writing unified schema...")
    conn = sqlite3.connect(str(output_db))
    create_schema(conn)
    seed_watersheds_registry(conn)
    populate_database(conn, deduped2)
    finalize_database(conn)
    print("\n[6/6] Creating views...")
    create_views(conn)
    print_summary(conn)
    conn.close()

    return {**site_stats, "dedupe1": dedupe1, "dedupe2": dedupe2}


def main() -> None:
    p = argparse.ArgumentParser(
        description=(
            "Merge Excel inputs, collapse sites within a distance threshold, "
            "dedupe visits twice (before and after site merge), and write a new SQLite DB."
        )
    )
    p.add_argument(
        "output_db",
        nargs="?",
        default=str((HERE / "../outputs/combined_consolidated.db").resolve()),
        help="Output SQLite path (default: venv/outputs/combined_consolidated.db)",
    )
    p.add_argument(
        "--radius-feet",
        type=float,
        default=10.0,
        help="Merge site identities with coordinates within this distance (default: 10 feet)",
    )
    args = p.parse_args()
    out = Path(args.output_db).resolve()
    stats = build_consolidated_db(out, radius_feet=args.radius_feet)
    d1: dict[str, int] = stats["dedupe1"]  # type: ignore[assignment]
    d2: dict[str, int] = stats["dedupe2"]  # type: ignore[assignment]
    print(f"\nConsolidated database ready: {out}")
    print(
        f"Sites: {stats['site_identities_in']} identities → {stats['site_identities_out']} "
        f"({stats['sites_collapsed']} merged within {args.radius_feet:g} ft)"
    )
    print(
        f"Samples: {d1['samples_in']} → {d1['samples_out']} after dedupe 1; "
        f"{d2['samples_in']} → {d2['samples_out']} after dedupe 2 "
        f"({d2['samples_removed']} more removed post-consolidation)"
    )


if __name__ == "__main__":
    main()
