"""Analyte canonicalization (Phase 2 - review-gated).

The raw analyte names carry the *unit* (and sometimes the *medium*) baked into the string:
``ca_mgl`` is calcium in mg/L, ``ca_meq`` the same element in meq/L, ``al_ppb`` aluminum in
water and ``al_ppb_ng_g`` aluminum in a solid (ng/g). The website therefore sees 212
"analytes" that are really a smaller set of measurements expressed several ways.

This module proposes a canonicalization: split each name into ``(species, medium, unit)`` and
group everything that is the same species in the same medium under one canonical analyte, with
the unit kept as an attribute (the ``lab_results.unit`` column already exists for this). It
does **not** convert values between units - that recomputes measured data and needs per-species
molar-mass/valence factors, so it is a separate, opt-in follow-up.

Genuinely different measurements are kept apart: solid (ng/g, µg/g) never merges with water
(ppb, mg/L); ratios, sums, charge balances, saturation indices and isotope-standard fields are
left exactly as-is (``action = keep``).

Nothing here is applied to the build yet. :func:`write_review_csv` emits a proposal for a human
to review; only after sign-off is the mapping wired into ``sql_injector._insert_lab_result``.
"""

from __future__ import annotations

import csv
import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent


# Dimensionless isotope ratios recorded under several spellings. These are the same
# measurement (a ratio has no unit), so the spellings collapse to one canonical analyte.
_ISOTOPE_RATIO_ALIASES: dict[str, str] = {
    "87sr_86sr": "87Sr/86Sr",
    "87sr_86sr_ratio2": "87Sr/86Sr",
    "sr87_sr86": "87Sr/86Sr",
    "88sr_84sr_ratio": "88Sr/84Sr",
}


# Unit suffixes, longest/most-specific first. Each maps the trailing token(s) of an analyte
# name to a display unit and the sample medium it implies (solid vs water).
_UNIT_SUFFIXES: list[tuple[str, str, str]] = [
    (r"_ppb_ng_g$", "ng/g", "solid"),
    (r"_ppm_ug_g$", "ug/g", "solid"),
    (r"_ng_g$", "ng/g", "solid"),
    (r"_ug_g$", "ug/g", "solid"),
    (r"_ppb$", "ppb", "water"),
    (r"_ppm$", "ppm", "water"),
    (r"_mg_l$", "mg/L", "water"),
    (r"_mgl$", "mg/L", "water"),
    (r"_meq_l$", "meq/L", "water"),
    (r"_meq$", "meq/L", "water"),
    (r"_mmol$", "mmol/L", "water"),
    (r"_molar$", "mol/L", "water"),
    (r"_ngl$", "ng/L", "water"),
    (r"_ug_l$", "ug/L", "water"),
]

# Spelled-out ion names -> canonical symbol. These are same-unit synonyms of the symbol form
# (e.g. ``chloride_ppm`` == ``cl_ppm``, ``bicarbonate`` == ``hco3`` in mg/L).
_SPELLED_OUT: dict[str, str] = {
    "bicarbonate": "hco3",
    "chloride": "cl",
    "fluoride": "f",
    "bromide": "br",
    "nitrate": "no3",
    "nitrite": "no2",
    "sulfate": "so4",
    "phosphate": "po4",
}

# Element/ion symbols we will canonicalize as simple species concentrations. Kept explicit so a
# ratio like ``ca_mg_ratio`` or a compound token like ``na_cl`` is never mistaken for a species.
_SPECIES = {
    "ag", "al", "as", "b", "ba", "bi", "br", "ca", "cd", "cl", "co", "cr", "cs", "cu", "f",
    "fe", "hco3", "k", "li", "mg", "mn", "mo", "na", "ni", "no2", "no3", "p", "pb", "po4",
    "rb", "sb", "se", "si", "sn", "so4", "sr", "th", "ti", "tl", "u", "v", "zn", "zr",
}

# Substrings that mark a name as NOT a simple species concentration - ratios, sums, balances,
# indices, isotope-standard bookkeeping, method tags. Safe as substrings (they never appear
# inside a plain "<species>_<unit>" name).
_KEEP_SUBSTRINGS = (
    "ratio", "_rel", "_sum", "balance", "saturation_index", "standard", "sigma", "_se_",
    "2se", "2_standard", "nbs_987", "milli_molar", "_molar_x1000", "t_d_s",
    "delta_18o", "smow", "endpoint", "titration", "_icp",  # ICP method, distinct measurement
    "nak", "cations", "anions", "coliform", "caffeine",
)

# Compound ion-pair tokens (Ca/Mg, Na/Cl, ...). Matched against the WHOLE name only - as a
# substring they would swallow real concentrations ("ca_mg" is inside "ca_mgl"). Their
# suffixed forms (e.g. "ca_mg_milli_molar") are already caught by _KEEP_SUBSTRINGS.
_KEEP_EXACT = frozenset({
    "hco3_cl", "na_cl", "na_k_cl", "ca_hco3", "ca_mg", "sr_ca", "mg_ca", "k_na", "na_so4",
    "ca_na", "ca_sr", "k_sr", "mg_na", "sr_na", "ba_sr", "sr_mg", "na_so4_cl",
})


@dataclass(frozen=True)
class AnalyteParse:
    raw: str
    species: str | None
    medium: str | None
    unit: str | None
    canonical: str
    action: str   # "merge" | "keep" | "typo?"


def _strip_unit(name: str) -> tuple[str, str | None, str | None]:
    """Return ``(stem, unit, medium)`` by removing a recognized unit suffix from ``name``."""
    for pat, unit, medium in _UNIT_SUFFIXES:
        m = re.search(pat, name)
        if m:
            return name[: m.start()], unit, medium
    return name, None, None


def parse_analyte(raw: str, count: int = 0) -> AnalyteParse:
    name = raw.strip().lower()

    # Isotope-ratio spelling twins fold onto one canonical (checked before the keep-markers,
    # since some spellings contain "ratio").
    iso = _ISOTOPE_RATIO_ALIASES.get(name)
    if iso is not None:
        return AnalyteParse(raw, None, None, "ratio", iso, "merge")

    # Anything carrying a ratio/sum/index/standard marker, or that is exactly a compound
    # ion-pair token, is left untouched.
    if name in _KEEP_EXACT or any(mark in name for mark in _KEEP_SUBSTRINGS):
        return AnalyteParse(raw, None, None, None, raw, "keep")

    stem, unit, medium = _strip_unit(name)
    species = _SPELLED_OUT.get(stem, stem)

    if species in _SPECIES and unit is not None:
        canonical = species.upper() if medium != "solid" else f"{species.upper()} (solid)"
        action = "merge"
    elif species in _SPECIES and unit is None:
        # A bare species with no unit token (e.g. ``bicarbonate``) - treat as the default
        # water concentration so it merges with its unit-bearing twin.
        canonical = species.upper()
        unit = "mg/L" if species in {"hco3"} else None
        action = "merge"
    else:
        canonical = raw
        action = "keep"

    if 0 < count < 5 and action == "keep":
        action = "typo?"  # very rare, unmatched -> flag as a probable one-off spelling
    return AnalyteParse(raw, species if action == "merge" else None, medium, unit, canonical, action)


@lru_cache(maxsize=None)
def canonicalize(raw: str | None) -> tuple[str | None, str | None]:
    """Map a raw analyte name to ``(canonical_analyte, unit)`` for storage.

    For a mergeable name the canonical species(+medium) and the unit parsed out of the name are
    returned (the unit belongs in ``lab_results.unit``, not the analyte string). For a kept name
    the original is returned with ``unit = None`` so the caller leaves the source unit in place.
    """
    if raw is None:
        return None, None
    p = parse_analyte(raw)
    if p.action == "merge":
        return p.canonical, p.unit
    return raw, None


def analyte_counts(db_path: Path) -> list[tuple[str, int]]:
    conn = sqlite3.connect(str(db_path))
    try:
        return conn.execute(
            "SELECT analyte, COUNT(*) FROM lab_results WHERE analyte IS NOT NULL "
            "GROUP BY analyte ORDER BY LOWER(analyte)"
        ).fetchall()
    finally:
        conn.close()


def build_mapping(db_path: Path) -> list[AnalyteParse]:
    return [parse_analyte(a, n) for a, n in analyte_counts(db_path)]


def write_review_csv(db_path: Path, out_path: Path | None = None) -> Path:
    """Write the canonicalization proposal next to the database for human review."""
    out_path = out_path or (db_path.parent / "analyte_canonicalization.csv")
    rows = build_mapping(db_path)
    counts = dict(analyte_counts(db_path))
    # Group size = how many raw analytes fold into each canonical (for the reviewer).
    canon_members: dict[str, int] = {}
    for r in rows:
        if r.action == "merge":
            canon_members[r.canonical] = canon_members.get(r.canonical, 0) + 1
    with out_path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["raw_analyte", "count", "action", "canonical", "species", "medium",
                    "unit", "group_size"])
        for r in sorted(rows, key=lambda x: (x.action != "merge", x.canonical.lower(), -counts.get(x.raw, 0))):
            w.writerow([r.raw, counts.get(r.raw, 0), r.action, r.canonical,
                        r.species or "", r.medium or "", r.unit or "",
                        canon_members.get(r.canonical, "") if r.action == "merge" else ""])
    return out_path


def summarize(db_path: Path) -> dict:
    rows = build_mapping(db_path)
    merged = [r for r in rows if r.action == "merge"]
    canon = {r.canonical for r in merged}
    return {
        "raw_analytes": len(rows),
        "merge_rows": len(merged),
        "canonical_after_merge": len(canon) + len([r for r in rows if r.action != "merge"]),
        "keep": len([r for r in rows if r.action == "keep"]),
        "typos": [r.raw for r in rows if r.action == "typo?"],
    }


def main() -> None:
    db = (HERE / "../outputs/watersheds/watersheds.db").resolve()
    out = write_review_csv(db)
    s = summarize(db)
    print(f"Analyte canonicalization proposal written to: {out}")
    print(f"  raw analytes:            {s['raw_analytes']}")
    print(f"  proposed 'merge' rows:   {s['merge_rows']}")
    print(f"  distinct analytes after: {s['canonical_after_merge']} (from {s['raw_analytes']})")
    print(f"  left as-is ('keep'):     {s['keep']}")
    print(f"  flagged as probable typo: {len(s['typos'])} -> {', '.join(s['typos']) or 'none'}")


if __name__ == "__main__":
    main()
