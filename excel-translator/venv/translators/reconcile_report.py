#!/usr/bin/env python3
"""Reconciliation report for the Watersheds site inventory.

Answers the question: *why are so many sites unresolved (no site_code), and what is the
specific fix for each group?* Unlike ``report_sites.py`` (which reports the built DB as-is),
this tool cross-references the **authoritative code columns** in the source spreadsheets
against the seeded registry, so it shows how many sites *would* resolve once the extractors
match on the right column.

Root-cause classes it distinguishes (see the module docstring in ``site_registry.py`` for the
resolution machinery):

  * **CODE-IN-WRONG-COLUMN** - the registry code exists in the source (Banner col D
    "Christian et al., 2011 Map Number"; Christian col CH "Map Number") but the extractor uses
    a descriptive column as the identity and resolution never looks at the code. Fixable by
    resolving on the code column + two format-normalization rules (see ``normalize_code``).
  * **MISSING-FROM-REGISTRY** - a code used in the data that has no registry entry at all
    (needs a SiteNames row with coordinates). Emitted to ``registry_codes_to_add.csv``.
  * **EXCLUDED** - sources that should not be in the watershed DB yet because their entries
    cannot be made complete (AC household study has no watershed sites; Mirasol has no codes
    yet). These are dropped from builds, not resolved.

Outputs, written next to the database:
  * ``reconciliation_report.md``     - narrative + tables
  * ``reconcile_by_source.csv``      - unresolved-site counts and recommended action per source
  * ``registry_codes_to_add.csv``    - codes used in the data but absent from the registry

Run after building the DB:  ``python reconcile_report.py``
"""

from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path

import pandas as pd  # type: ignore

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import site_registry  # noqa: E402

INPUTS = (HERE / "../inputs/Watersheds").resolve()

# Sources that are excluded from watershed builds for now (kept in code, not injected).
#   ac      - Austin Community household study; its "sites" are per-sample household IDs and
#             its "watershed" is a study label, not a watershed. Belongs in its own dataset.
#   mirasol - real spring sites but no site codes assigned yet; would be missing the code
#             field. Re-include once codes are provided.
EXCLUDED_SOURCES = {"ac": "Austin Community household study (not watershed sites)",
                    "mirasol": "Mirasol Springs (no site codes yet)",
                    "joslyn": "REU 2024 summary (sites not yet determined)"}

# Authoritative site-code column in each source spreadsheet (0-based). These are the columns
# the fixed extractors should resolve on.
CODE_COLUMNS = {
    "Banner_Master_110524HS.xlsx": {
        "sheet": "MASTER", "header": None, "data_start": 4,
        "code_col": 3,   # col D  "Christian et al., 2011 Map Number"
        "ws_col": 0,     # col A  Watershed
        "label": "Banner (col D map number)",
    },
    "Christian Supp Data.xlsx": {
        "sheet": "Geochemical Data", "header": None, "data_start": 8,
        "code_col": 85,  # col CH  "Map Number"
        "ws_col": 87,    # col CJ  Watershed
        "label": "Christian Supp (col CH map number)",
    },
}


# --------------------------------------------------------------------------------------
# Code normalization: fold the two systematic format families onto registry codes.
#   OC-<n>   ->  ONC-<n>      (data drops the N of the Onion TLA)
#   BUC-<n>  ->  BUC<n>T / BUC<n>   (data hyphenates; registry suffixes tributaries with T)
# plus punctuation-insensitive and trailing-T matching for the general case.
# --------------------------------------------------------------------------------------

def _norm(code: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(code).lower())


def _loose(code: str) -> str:
    b = _norm(code)
    return b[:-1] if b.endswith("t") else b


def build_code_resolver(seeded: set[str]):
    """Return ``resolve(code) -> (registry_code | None, rule)`` over the seeded code set."""
    by_norm: dict[str, str] = {}
    for s in seeded:
        by_norm.setdefault(_norm(s), s)
    by_loose: dict[str, list[str]] = {}
    for s in seeded:
        by_loose.setdefault(_loose(s), []).append(s)

    def match_one(s: str):
        if s in seeded:
            return s, "exact"
        if _norm(s) in by_norm:
            return by_norm[_norm(s)], "punctuation"
        cands = by_loose.get(_loose(s))
        if cands and len(cands) == 1:
            return cands[0], "trailing-T"
        return None, None

    alias_norm = {_norm(k): v for k, v in site_registry.CODE_ALIASES.items()}

    def resolve(code):
        raw = str(code).strip()
        if not raw or raw.lower() in ("-", "nan", "none"):
            return None, "blank"
        hit, rule = match_one(raw)
        if hit:
            return hit, rule
        target = alias_norm.get(_norm(raw))
        if target:
            hit, _ = match_one(target)
            if hit:
                return hit, "code-alias"
        m = re.match(r"(?i)^OC(?:-)?(\d.*)$", raw)  # OC-15 / OC19.1T -> ONC-...
        if m:
            for cand in (f"ONC-{m.group(1)}", f"ONC{m.group(1)}"):
                hit, _ = match_one(cand)
                if hit:
                    return hit, "OC->ONC"
        return None, "missing"

    return resolve


# --------------------------------------------------------------------------------------
# Data gathering
# --------------------------------------------------------------------------------------

def _source_of_site(conn: sqlite3.Connection, site_id: int) -> str:
    row = conn.execute(
        "SELECT sample_key FROM samples WHERE site_id=? LIMIT 1", (site_id,)
    ).fetchone()
    if not row or not row[0]:
        return "(no samples)"
    return str(row[0]).split("|")[0]


def db_state(conn: sqlite3.Connection) -> dict:
    def n(q):
        return conn.execute(q).fetchone()[0]
    return {
        "total": n("SELECT COUNT(*) FROM sites"),
        "coded": n("SELECT COUNT(*) FROM sites WHERE site_code IS NOT NULL"),
        "unresolved": n("SELECT COUNT(*) FROM sites WHERE unresolved=1"),
        "missing_latlon": n("SELECT COUNT(*) FROM sites WHERE latitude IS NULL"),
        "missing_watershed": n("SELECT COUNT(*) FROM sites WHERE watershed IS NULL OR watershed=''"),
    }


def unresolved_by_source(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT site_id, latitude FROM sites WHERE unresolved=1").fetchall()
    n_sites: Counter = Counter()
    n_coords: Counter = Counter()
    for site_id, lat in rows:
        src = _source_of_site(conn, site_id)
        n_sites[src] += 1
        if lat is not None:
            n_coords[src] += 1
    out = []
    for src, cnt in n_sites.most_common():
        out.append({
            "source": src,
            "unresolved_sites": cnt,
            "have_coords": n_coords[src],
            "excluded": src in EXCLUDED_SOURCES,
            "note": EXCLUDED_SOURCES.get(src, ""),
        })
    return out


def reconcile_code_column(fname: str, cfg: dict, resolve) -> dict:
    """Read a source spreadsheet's authoritative code column and classify each distinct code."""
    path = INPUTS / fname
    df = pd.read_excel(path, sheet_name=cfg["sheet"], header=cfg["header"])
    codes = df.iloc[cfg["data_start"]:, cfg["code_col"]].dropna()
    codes = [str(x).strip() for x in codes if str(x).strip() and str(x).strip() != "-"]
    distinct = sorted(set(codes))
    buckets = {"exact": [], "punctuation": [], "trailing-T": [], "OC->ONC": [],
               "code-alias": [], "missing": []}
    for code in distinct:
        _, rule = resolve(code)
        buckets.setdefault(rule, []).append(code)
    return {
        "label": cfg["label"],
        "file": fname,
        "n_rows_with_code": len(codes),
        "n_distinct": len(distinct),
        "buckets": buckets,
    }


# --------------------------------------------------------------------------------------
# Report writing
# --------------------------------------------------------------------------------------

def write_report(db_path: Path, registry_path: Path | None) -> dict:
    conn = sqlite3.connect(str(db_path))
    out_dir = db_path.parent

    seeded = set(r[0] for r in conn.execute(
        "SELECT site_code FROM sites WHERE site_code IS NOT NULL"))
    resolve = build_code_resolver(seeded)

    state = db_state(conn)
    by_source = unresolved_by_source(conn)
    recons = [reconcile_code_column(f, cfg, resolve) for f, cfg in CODE_COLUMNS.items()]

    # --- CSV: per-source summary ---
    _write_csv(out_dir / "reconcile_by_source.csv",
               ["source", "unresolved_sites", "have_coords", "excluded", "note"],
               [(r["source"], r["unresolved_sites"], r["have_coords"],
                 int(r["excluded"]), r["note"]) for r in by_source])

    # --- CSV: codes to add to the registry ---
    to_add_rows = []
    for rec in recons:
        for code in rec["buckets"].get("missing", []):
            to_add_rows.append((code, rec["file"]))
    _write_csv(out_dir / "registry_codes_to_add.csv", ["code", "used_in_file"], to_add_rows)

    # --- Markdown ---
    md = _render_markdown(state, by_source, recons)
    (out_dir / "reconciliation_report.md").write_text(md)

    conn.close()
    return {"state": state, "by_source": by_source, "recons": recons,
            "codes_to_add": sorted(set(c for c, _ in to_add_rows))}


def _write_csv(path: Path, header: list[str], rows) -> None:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def _render_markdown(state, by_source, recons) -> str:
    L = []
    L.append("# Watersheds Site Reconciliation Report\n")
    L.append("Cross-references the authoritative site-code columns in the source spreadsheets "
             "against the seeded registry, to show why sites are unresolved and the specific "
             "fix for each group.\n")

    L.append("## 1. Current database state\n")
    L.append(f"- Total sites: **{state['total']}**")
    L.append(f"- With a site_code (resolved): **{state['coded']}**")
    L.append(f"- Unresolved (no code, auto-created): **{state['unresolved']}**")
    L.append(f"- Missing lat/long: **{state['missing_latlon']}**")
    L.append(f"- Missing watershed: **{state['missing_watershed']}**\n")

    L.append("## 2. Unresolved sites by source\n")
    L.append("| Source | Unresolved | Have coords | Status |")
    L.append("|---|---:|---:|---|")
    for r in by_source:
        status = f"EXCLUDE - {r['note']}" if r["excluded"] else "fix scraper / add codes"
        L.append(f"| {r['source']} | {r['unresolved_sites']} | {r['have_coords']} | {status} |")
    L.append("")

    L.append("## 3. Authoritative code-column reconciliation\n")
    L.append("For sources whose registry code lives in a known column, how the distinct codes "
             "line up with the seeded registry once we resolve on that column:\n")
    for rec in recons:
        b = rec["buckets"]
        resolvable = sum(len(v) for k, v in b.items() if k not in ("missing", "blank"))
        L.append(f"### {rec['label']}  (`{rec['file']}`)\n")
        L.append(f"- Rows carrying a code: **{rec['n_rows_with_code']}**")
        L.append(f"- Distinct codes: **{rec['n_distinct']}**")
        L.append(f"- **Resolvable: {resolvable}/{rec['n_distinct']}**")
        L.append(f"  - exact match: {len(b['exact'])}")
        L.append(f"  - via punctuation fold: {len(b['punctuation'])}  {b['punctuation'] or ''}")
        L.append(f"  - via trailing-T fold (Bull): {len(b['trailing-T'])}  {b['trailing-T'] or ''}")
        L.append(f"  - via OC->ONC fold (Onion): {len(b['OC->ONC'])}  {b['OC->ONC'] or ''}")
        L.append(f"  - via code-alias: {len(b.get('code-alias', []))}  {b.get('code-alias') or ''}")
        L.append(f"- **Missing from registry: {len(b['missing'])}**  {b['missing'] or ''}\n")

    L.append("## 4. Normalization rules to implement in the resolver\n")
    L.append("1. **Resolve on the code column, not the description.** Extractors must pass the "
             "Map Number (Banner col D / Christian col CH) as the site code.")
    L.append("2. **Punctuation-insensitive code match** (`BUC-1` = `BUC1`).")
    L.append("3. **Trailing-`T` fold** for Bull tributaries (`BUC-7` = `BUC7T`).")
    L.append("4. **`OC` -> `ONC` fold** for Onion Creek (`OC-15` = `ONC-15`).\n")

    L.append("## 5. Excluded from builds\n")
    for src, note in EXCLUDED_SOURCES.items():
        L.append(f"- **{src}** - {note}")
    L.append("")
    L.append("## 6. Registry additions needed\n")
    all_missing = sorted(set(c for rec in recons for c in rec["buckets"].get("missing", [])))
    L.append(f"Codes used in the data but with no registry entry (need coordinates): "
             f"**{len(all_missing)}** - see `registry_codes_to_add.csv`.")
    L.append(f"\n`{', '.join(all_missing)}`\n")
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--db", type=Path,
                    default=(HERE / "../outputs/watersheds/watersheds.db").resolve())
    args = ap.parse_args()
    result = write_report(args.db, None)
    s = result["state"]
    print("Reconciliation report written next to:", args.db)
    print(f"  sites={s['total']}  coded={s['coded']}  unresolved={s['unresolved']}")
    for rec in result["recons"]:
        b = rec["buckets"]
        resolvable = sum(len(v) for k, v in b.items() if k not in ("missing", "blank"))
        print(f"  {rec['label']}: {resolvable}/{rec['n_distinct']} resolvable, "
              f"{len(b['missing'])} missing")
    print(f"  registry codes to add: {result['codes_to_add']}")


if __name__ == "__main__":
    main()
