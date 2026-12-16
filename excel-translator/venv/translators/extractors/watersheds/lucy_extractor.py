"""REU 2024 'Lucy' transect (Boggy Creek) -> canonical rows + canonical-site seeding.

Column scrape is ``joslyn_extractor`` (same headers). This module only maps
field IDs onto ``BOG-*`` codes and seeds the transect sites those codes need.

The ``Lucy`` sheet of ``REU2024_DataSummary_HSclean.xlsx`` is a downstream transect between
``BOG-7`` (Greenbelt Rosewood) and ``BOG-8`` (Govalle Park TF), sampled 2024-06-13 by Lucy
Cooper and an REU student. Its field IDs (``BC 500``, ``C 0``, ``AC 500``, ...) map onto
``BOG-7.1..7.6`` / ``BOG-8`` / ``BOG-8.1`` / ``BOG-8.2``.

``BOG-8`` already exists in the SiteNames registry; the sub-points ``BOG-7.1..7.6``,
``BOG-8.1``, ``BOG-8.2`` do not, so :func:`seed_lucy_transect_sites` creates them (with the
field IDs as aliases and a note recording the field IDs + sampler) before injection. The same
field IDs also arrive via the Boggy Pagan 'All' sheet; the aliases let those rows resolve onto
the same canonical sites instead of staying unresolved.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd  # type: ignore

import site_registry  # type: ignore[import-not-found]


REU_FILENAME = "REU2024_DataSummary_HSclean.xlsx"
LUCY_SHEET = "Lucy"
LUCY_WATERSHED = "Boggy Creek"
SAMPLER_NOTE = "Sampled by Lucy Cooper + REU student"


# Field ID (as written in the 'Lucy'/Boggy sheets) -> canonical BOG site code.
# C 500 and C 500-2 are two field IDs for the same site (BOG-7.5). C 1000 -> BOG-8 (existing).
TRANSECT_CODE_BY_LABEL: dict[str, str] = {
    "BC 500": "BOG-7.1",
    "BC 250": "BOG-7.2",
    "C 0": "BOG-7.3",
    "C 250": "BOG-7.4",
    "C 500": "BOG-7.5",
    "C 500-2": "BOG-7.5",
    "C 750": "BOG-7.6",
    "C 1000": "BOG-8",
    "AC 250": "BOG-8.1",
    "AC 500": "BOG-8.2",
}


def parse_lucy_summary(xlsx_path: str) -> pd.DataFrame:
    """Parse the 'Lucy' sheet into canonical rows, tagging each with its mapped BOG code.

    Reuses the REU 'Joslyn'-sheet parser (identical layout); the field-ID -> code mapping is
    written into ``site_code_raw`` so rows resolve by code onto the seeded transect sites.
    """
    from .joslyn_extractor import _load_sheet, _sheet_to_canonical

    df = _sheet_to_canonical(_load_sheet(xlsx_path, LUCY_SHEET))
    df["site_code_raw"] = df["site_name"].map(TRANSECT_CODE_BY_LABEL)
    return df


def _float(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _lucy_coords(xlsx_path: str) -> dict[str, tuple[float | None, float | None]]:
    """First (lat, lon) seen for each field ID in the 'Lucy' sheet."""
    df = pd.read_excel(xlsx_path, sheet_name=LUCY_SHEET, header=0)
    df.columns = [str(c).strip() for c in df.columns]
    out: dict[str, tuple[float | None, float | None]] = {}
    for _, row in df.iterrows():
        label = row.get("Site")
        if label is None or (isinstance(label, float) and pd.isna(label)):
            continue
        label = str(label).strip()
        if label and label not in out:
            out[label] = (_float(row.get("Lat")), _float(row.get("Long")))
    return out


def seed_lucy_transect_sites(conn: sqlite3.Connection, input_dir) -> dict[str, int]:
    """Create/annotate the Lucy transect sites before injection.

    New sub-points (BOG-7.1..7.6, 8.1, 8.2) are inserted as resolved Boggy sites with the
    field IDs as aliases and a note. Existing sites (BOG-8) only get the alias + an appended
    note. Idempotent per build (DBs are rebuilt from scratch).
    """
    path = Path(input_dir) / REU_FILENAME
    if not path.exists():
        return {"sites_added": 0}
    coords = _lucy_coords(str(path))

    labels_by_code: dict[str, list[str]] = {}
    for label, code in TRANSECT_CODE_BY_LABEL.items():
        labels_by_code.setdefault(code, []).append(label)

    c = conn.cursor()
    added = 0
    for code, labels in labels_by_code.items():
        lat = lon = None
        for lb in labels:
            la, lo = coords.get(lb, (None, None))
            if la is not None:
                lat, lon = la, lo
                break
        note = f"Field IDs: {', '.join(labels)}. {SAMPLER_NOTE}."

        existing = c.execute(
            "SELECT site_id, notes FROM sites WHERE site_code = ?", (code,)
        ).fetchone()
        if existing:
            site_id = int(existing[0])
            prior = existing[1]
            merged = f"{prior} | {note}" if prior else note
            c.execute("UPDATE sites SET notes = ? WHERE site_id = ?", (merged, site_id))
        else:
            c.execute(
                "INSERT INTO sites (site_code, site_name, latitude, longitude, watershed, notes, unresolved) "
                "VALUES (?, ?, ?, ?, ?, ?, 0)",
                (code, labels[0], lat, lon, LUCY_WATERSHED, note),
            )
            site_id = int(c.lastrowid)
            added += 1

        for lb in labels:
            na = site_registry.normalize_name(lb)
            if not na or site_registry.is_number_only(na):
                continue
            c.execute(
                "INSERT OR IGNORE INTO site_aliases (site_id, alias, normalized_alias) VALUES (?, ?, ?)",
                (site_id, lb, na),
            )
    conn.commit()
    print(f"  [lucy] seeded {added} new transect sites (+aliases/notes on {len(labels_by_code)} codes)")
    return {"sites_added": added}
