#!/usr/bin/env python3
"""Report the site inventory for a built database.

Produces, next to the database:
  * ``sites_with_codes.csv``            - every canonical site (has a valid SiteNames code)
  * ``sites_without_codes.csv``         - sites found in the data that did NOT resolve to a code
  * ``registry_sites_missing_code.csv`` - SiteNames rows that have no code assigned yet
  * ``sites_missing_coords.csv``        - sites with no latitude/longitude, for manual backfill
  * ``site_report.md``                  - a human-readable summary + code validation

Run after building the database (e.g. ``python build_databases.py``).
"""

from __future__ import annotations

import argparse
import csv
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import site_registry  # noqa: E402


def _default_db() -> Path:
    return (HERE / "../outputs/watersheds/watersheds.db").resolve()


def _write_csv(path: Path, header: list[str], rows: list[tuple]) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def report(db_path: Path, registry_path: Path | None) -> dict:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    out_dir = db_path.parent

    # --- List 1: all canonical sites (with a code) ---
    coded = conn.execute(
        "SELECT s.site_code, s.site_name, s.description, s.classification, s.watershed, "
        "  s.latitude, s.longitude, "
        "  (SELECT COUNT(*) FROM site_aliases a WHERE a.site_id = s.site_id) AS n_aliases, "
        "  (SELECT COUNT(*) FROM samples sm WHERE sm.site_id = s.site_id) AS n_samples "
        "FROM sites s WHERE s.site_code IS NOT NULL "
        "ORDER BY s.watershed, s.site_code"
    ).fetchall()
    _write_csv(
        out_dir / "sites_with_codes.csv",
        ["site_code", "site_name", "description", "classification", "watershed",
         "latitude", "longitude", "n_aliases", "n_samples"],
        [tuple(r) for r in coded],
    )

    # --- Sites with no coordinates (for manual backfill) ---
    no_coords = conn.execute(
        "SELECT s.site_code, s.site_name, s.watershed, s.unresolved, "
        "  (SELECT COUNT(*) FROM samples sm WHERE sm.site_id = s.site_id) AS n_samples "
        "FROM sites s WHERE s.latitude IS NULL OR s.longitude IS NULL "
        "ORDER BY s.unresolved, n_samples DESC, s.site_name"
    ).fetchall()
    _write_csv(
        out_dir / "sites_missing_coords.csv",
        ["site_code", "site_name", "watershed", "unresolved", "n_samples"],
        [tuple(r) for r in no_coords],
    )

    # --- List 2: sites found in the data with NO code (unresolved) ---
    unresolved = conn.execute(
        "SELECT s.site_name, s.watershed, s.latitude, s.longitude, "
        "  (SELECT COUNT(*) FROM samples sm WHERE sm.site_id = s.site_id) AS n_samples "
        "FROM sites s WHERE s.unresolved = 1 "
        "ORDER BY n_samples DESC, s.site_name"
    ).fetchall()
    _write_csv(
        out_dir / "sites_without_codes.csv",
        ["site_name", "watershed", "latitude", "longitude", "n_samples"],
        [tuple(r) for r in unresolved],
    )

    # --- Code validation: uniqueness + validity ---
    all_codes = [r["site_code"] for r in coded]
    dupes = sorted({c for c in all_codes if all_codes.count(c) > 1})
    invalid = sorted(
        c for c in all_codes
        if not c or not c.strip() or site_registry.is_number_only(site_registry.normalize_name(c))
    )

    # --- SiteNames rows that still lack a code ---
    missing_rows: list[tuple] = []
    if registry_path and Path(registry_path).exists():
        for rec in site_registry.load_registry_workbook(registry_path):
            if rec.site_code:
                continue
            aliases = [
                a for a in rec.aliases
                if not site_registry.is_number_only(site_registry.normalize_name(a))
            ]
            missing_rows.append((rec.site_name, rec.watershed, rec.latitude, rec.longitude, "; ".join(aliases)))
        _write_csv(
            out_dir / "registry_sites_missing_code.csv",
            ["site_name", "watershed", "latitude", "longitude", "aliases"],
            missing_rows,
        )

    # --- Markdown summary ---
    unresolved_samples = sum(r["n_samples"] for r in unresolved)
    total_samples = conn.execute("SELECT COUNT(*) FROM samples").fetchone()[0]
    lines = [
        f"# Site inventory — {db_path.name}",
        "",
        f"- Canonical sites (with SiteNames code): **{len(coded)}**",
        f"- Codes unique: **{'yes' if not dupes else 'NO — ' + ', '.join(dupes)}**",
        f"- Codes valid (non-empty, not number-only): **{'yes' if not invalid else 'NO — ' + ', '.join(invalid)}**",
        f"- Sites found in data WITHOUT a code: **{len(unresolved)}** "
        f"({unresolved_samples} of {total_samples} samples)",
        f"- SiteNames rows still missing a code: **{len(missing_rows)}**",
        f"- Sites missing coordinates: **{len(no_coords)}**",
        "",
        "Files written next to the database:",
        "- `sites_with_codes.csv`",
        "- `sites_without_codes.csv`",
        "- `registry_sites_missing_code.csv`",
        "- `sites_missing_coords.csv`",
        "",
        "## Top data sites needing a code (by sample count)",
        "",
        "| site_name | watershed | lat | lon | samples |",
        "| --- | --- | --- | --- | --- |",
    ]
    for r in unresolved[:40]:
        lines.append(
            f"| {r['site_name']} | {r['watershed'] or ''} | "
            f"{r['latitude'] if r['latitude'] is not None else ''} | "
            f"{r['longitude'] if r['longitude'] is not None else ''} | {r['n_samples']} |"
        )
    (out_dir / "site_report.md").write_text("\n".join(lines) + "\n")

    conn.close()
    return {
        "coded": len(coded),
        "unresolved": len(unresolved),
        "unresolved_samples": unresolved_samples,
        "missing_code_registry": len(missing_rows),
        "duplicate_codes": dupes,
        "invalid_codes": invalid,
        "out_dir": out_dir,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Report the coded/uncoded site inventory for a database.")
    p.add_argument("db", nargs="?", default=str(_default_db()), help="SQLite DB path")
    p.add_argument("--registry", default=str(site_registry.WATERSHEDS_REGISTRY_PATH),
                   help="SiteNames registry workbook (for the missing-code list)")
    args = p.parse_args()
    stats = report(Path(args.db).resolve(), Path(args.registry))
    print(f"Canonical sites (coded):        {stats['coded']}")
    print(f"Data sites WITHOUT a code:      {stats['unresolved']} "
          f"({stats['unresolved_samples']} samples)")
    print(f"SiteNames rows missing a code:  {stats['missing_code_registry']}")
    print(f"Duplicate codes: {stats['duplicate_codes'] or 'none'}")
    print(f"Invalid codes:   {stats['invalid_codes'] or 'none'}")
    print(f"Reports written to: {stats['out_dir']}")


if __name__ == "__main__":
    main()
