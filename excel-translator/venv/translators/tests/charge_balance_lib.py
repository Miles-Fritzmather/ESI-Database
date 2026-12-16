"""Charge-balance helpers: convert major-ion lab rows to meq/L and compare to stored CB%."""

from __future__ import annotations

import math
import re
import sqlite3
from dataclasses import dataclass
from typing import Iterable


# Equivalent weight (mg/meq) = atomic_mass / |charge|  => meq/L = (mg/L) / EW_mg_per_meq
_MG_PER_MEQ: dict[str, float] = {
    "ca": 40.078 / 2,
    "mg": 24.305 / 2,
    "na": 22.98977 / 1,
    "k": 39.0983 / 1,
    "sr": 87.62 / 2,
    "hco3": 61.017 / 1,
    "cl": 35.45 / 1,
    "so4": 96.06 / 2,
    "no3": 62.004 / 1,
    "f": 18.998403 / 1,
}

_CATIONS = frozenset({"ca", "mg", "na", "k", "sr"})
_ANIONS = frozenset({"hco3", "cl", "so4", "no3", "f"})

# Valence magnitude for mmol/L -> meq/L
_VALENCE: dict[str, int] = {
    "ca": 2,
    "mg": 2,
    "na": 1,
    "k": 1,
    "sr": 2,
    "hco3": 1,
    "cl": 1,
    "so4": 2,
    "no3": 1,
    "f": 1,
}


def _norm_unit(u: str | None) -> str:
    if not u:
        return ""
    return str(u).strip().lower()


def _ion_from_analyte(a: str) -> str | None:
    s = str(a).lower()
    for ion in sorted(_MG_PER_MEQ.keys(), key=len, reverse=True):
        if re.search(rf"(^|_){re.escape(ion)}(_|$)", s):
            return ion
    return None


def _classify_ion(ion: str) -> str | None:
    if ion in _CATIONS:
        return "cation"
    if ion in _ANIONS:
        return "anion"
    return None


def mg_l_to_meq_l(ion: str, mg_l: float) -> float:
    ew = _MG_PER_MEQ.get(ion)
    if ew is None or mg_l is None or math.isnan(mg_l) or math.isinf(mg_l):
        return 0.0
    return float(mg_l) / ew


@dataclass(frozen=True)
class SubmissionIons:
    lab_submission_id: int
    sample_id: int
    cation_meq: float
    anion_meq: float
    stored_cb_pct: float | None


def fetch_submission_ion_rows(conn: sqlite3.Connection) -> list[tuple[int, int, str, str | None, float | None]]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT ls.lab_submission_id, ls.sample_id, lr.analyte, lr.unit, lr.value
        FROM lab_results lr
        JOIN lab_submissions ls ON lr.lab_submission_id = ls.lab_submission_id
        WHERE lr.value IS NOT NULL
        """
    )
    return [(int(r[0]), int(r[1]), str(r[2]), r[3], float(r[4]) if r[4] is not None else None) for r in cur.fetchall()]


def fetch_submission_sample_keys(conn: sqlite3.Connection) -> dict[int, str]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT ls.lab_submission_id, s.sample_key
        FROM lab_submissions ls
        JOIN samples s ON s.sample_id = ls.sample_id
        """
    )
    return {int(r[0]): str(r[1]) for r in cur.fetchall() if r[1] is not None}


def fetch_stored_charge_balance(conn: sqlite3.Connection) -> dict[int, float]:
    cur = conn.cursor()
    cur.execute(
        """
        SELECT lr.lab_submission_id, lr.value
        FROM lab_results lr
        WHERE lr.analyte = 'charge_balance_pct' AND lr.value IS NOT NULL
        """
    )
    out: dict[int, float] = {}
    for sid, val in cur.fetchall():
        out[int(sid)] = float(val)
    return out


def _meq_contribution(ion: str, analyte: str, unit: str, val: float) -> tuple[int, float] | None:
    """Return (priority, meq/L contribution) or None. Higher priority wins per (submission, ion)."""
    u = _norm_unit(unit)
    if analyte == "charge_balance_pct":
        return None
    z = _VALENCE.get(ion)
    if z is None:
        return None
    if ("_meq" in analyte or analyte.endswith("_meq")) and ("meq" in u or u == "meq/l" or "meq/l" in u) and "mmol" not in u:
        return (3, float(val))
    if "mmol" in u or analyte.endswith("_mmol"):
        return (2, float(val) * z)
    if u in {"mg/l", "ppm"} or "mg/l" in u or u == "ppm":
        if "_mgl" in analyte or analyte.endswith("_ppm") or "ppm" in analyte:
            return (1, mg_l_to_meq_l(ion, float(val)))
    if u == "ppb":
        return (1, mg_l_to_meq_l(ion, float(val) / 1000.0))
    return None


def summarize_submissions(conn: sqlite3.Connection) -> list[SubmissionIons]:
    stored = fetch_stored_charge_balance(conn)
    sample_map: dict[int, int] = {}
    # (lab_submission_id, ion) -> list of (priority, meq)
    ion_best: dict[tuple[int, str], list[tuple[int, float]]] = {}
    for lsid, sample_id, analyte, unit, val in fetch_submission_ion_rows(conn):
        sample_map[lsid] = sample_id
        if analyte == "charge_balance_pct":
            continue
        if "_molar" in analyte:
            continue
        if val is None:
            continue
        if not math.isfinite(val):
            continue
        ion = _ion_from_analyte(analyte)
        if ion is None:
            continue
        if _classify_ion(ion) is None:
            continue
        contrib = _meq_contribution(ion, analyte, unit or "", float(val))
        if contrib is None:
            continue
        prio, meq = contrib
        if meq == 0.0:
            continue
        ion_best.setdefault((lsid, ion), []).append((prio, meq))

    buckets: dict[int, dict[str, float]] = {}
    for (lsid, ion), lst in ion_best.items():
        best_prio = max(p[0] for p in lst)
        meq = max((p[1] for p in lst if p[0] == best_prio), default=0.0)
        kind = _classify_ion(ion)
        if kind is None:
            continue
        d = buckets.setdefault(lsid, {"cation": 0.0, "anion": 0.0})
        d[kind] += meq

    rows: list[SubmissionIons] = []
    for lsid, parts in sorted(buckets.items(), key=lambda kv: kv[0]):
        c = parts["cation"]
        a = parts["anion"]
        rows.append(
            SubmissionIons(
                lab_submission_id=lsid,
                sample_id=sample_map.get(lsid, -1),
                cation_meq=c,
                anion_meq=a,
                stored_cb_pct=stored.get(lsid),
            )
        )
    return rows


def charge_balance_percent(cation_meq: float, anion_meq: float) -> float | None:
    if cation_meq <= 0 and anion_meq <= 0:
        return None
    denom = cation_meq + anion_meq
    if denom <= 0:
        return None
    return 100.0 * (cation_meq - anion_meq) / denom


def compare_stored_vs_computed(
    submissions: Iterable[SubmissionIons],
    *,
    submission_sample_key: dict[int, str] | None = None,
    allowed_sample_key_prefixes: tuple[str, ...] | None = ("master|", "banner_hs_xlsx|", "banner_hs_v1|"),
    min_each_side_meq: float = 0.05,
    max_abs_stored_cb: float = 120.0,
    abs_tol: float = 3.5,
) -> tuple[int, int, int, int, list[tuple[int, str, float, float]]]:
    """Returns (n_with_stored, n_in_scope, n_evaluated, n_passed, failures as (lsid, sample_key, stored, computed))."""
    fails: list[tuple[int, str, float, float]] = []
    n_stored = 0
    n_scope = 0
    n_eval = 0
    n_pass = 0
    for s in submissions:
        if s.stored_cb_pct is None:
            continue
        n_stored += 1
        key = submission_sample_key.get(s.lab_submission_id, "") if submission_sample_key else ""
        if allowed_sample_key_prefixes:
            if not key or not any(key.startswith(p) for p in allowed_sample_key_prefixes):
                continue
        n_scope += 1
        if abs(s.stored_cb_pct) > max_abs_stored_cb:
            continue
        if s.cation_meq < min_each_side_meq or s.anion_meq < min_each_side_meq:
            continue
        n_eval += 1
        cb = charge_balance_percent(s.cation_meq, s.anion_meq)
        if cb is None:
            fails.append((s.lab_submission_id, key or "?", s.stored_cb_pct, float("nan")))
            continue
        if abs(cb - s.stored_cb_pct) <= abs_tol:
            n_pass += 1
        else:
            fails.append((s.lab_submission_id, key or "?", s.stored_cb_pct, cb))
    return n_stored, n_scope, n_eval, n_pass, fails


def global_meq_totals(conn: sqlite3.Connection) -> tuple[float, float]:
    subs = summarize_submissions(conn)
    return sum(s.cation_meq for s in subs), sum(s.anion_meq for s in subs)


def format_charge_balance_audit(conn: sqlite3.Connection) -> str:
    keys = fetch_submission_sample_keys(conn)
    subs = summarize_submissions(conn)
    n_stored, n_scope, n_eval, n_pass, fails = compare_stored_vs_computed(
        subs,
        submission_sample_key=keys,
        allowed_sample_key_prefixes=("master|", "banner_hs_xlsx|", "banner_hs_v1|"),
        min_each_side_meq=0.05,
        max_abs_stored_cb=120.0,
        abs_tol=3.5,
    )
    lines = [
        "Charge balance audit (MASTER / Banner submissions with stored CB and major-ion panel)",
        f"  Submissions with stored charge_balance_pct: {n_stored}",
        f"  In scope (sample_key prefix master| or banner_hs_*|): {n_scope}",
        f"  Evaluated (min 0.05 meq each side, |stored|<=120%): {n_eval}",
        f"  Passed (|computed-stored| <= 3.5%): {n_pass}",
        f"  Fail rate (of evaluated): {(n_eval - n_pass) / n_eval * 100:.2f}%" if n_eval else "  Fail rate: n/a",
    ]
    if fails:
        lines.append("  First failures (lab_submission_id, sample_key, stored%, computed%):")
        for row in fails[:25]:
            lines.append(f"    {row[0]}\t{row[1]}\t{row[2]:.4g}\t{row[3]}")
    return "\n".join(lines) + "\n"
