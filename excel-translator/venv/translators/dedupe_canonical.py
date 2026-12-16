"""Deduplicate canonical long-format rows before database injection."""

from __future__ import annotations

import math
from typing import Any

import pandas as pd  # type: ignore

from sql_injector import _lab_value_and_detection_limits, _normalize, _text, _to_float


def _round_coord(v: float | None, places: int = 5) -> float | None:
    if v is None:
        return None
    return round(float(v), places)


def _spot_key(row: pd.Series) -> tuple[Any, ...]:
    return (
        _text(row.get("site_name"), fallback="Unknown Site"),
        _round_coord(_to_float(row.get("latitude"))),
        _round_coord(_to_float(row.get("longitude"))),
    )


def _sample_calendar_day(row: pd.Series) -> str:
    raw = _normalize(row.get("sample_datetime"))
    if raw is None:
        return "unknown"
    if isinstance(raw, pd.Timestamp):
        if pd.isna(raw):
            return "unknown"
        return raw.date().isoformat()
    s = str(raw).strip()
    if not s or s.lower() == "unknown":
        return "unknown"
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    parsed = pd.to_datetime(s, errors="coerce")
    if pd.isna(parsed):
        return "unknown"
    return parsed.date().isoformat()


def _value_fingerprint(v: float | None) -> str | None:
    if v is None:
        return None
    if math.isinf(v):
        return "inf" if v > 0 else "-inf"
    if math.isnan(v):
        return None
    return repr(float(v))


def _field_results_fingerprint(row: pd.Series) -> tuple[str, ...]:
    """Field measurements stored on ``field_results`` (one value per sample visit)."""
    return (
        _value_fingerprint(_to_float(row.get("ph"))) or "",
        _value_fingerprint(_to_float(row.get("temperature_c"))) or "",
        _value_fingerprint(_to_float(row.get("conductivity_us"))) or "",
        _value_fingerprint(_to_float(row.get("tds_mgl"))) or "",
        _value_fingerprint(_to_float(row.get("alkalinity_meq"))) or "",
        _value_fingerprint(_to_float(row.get("total_coliform_mpn"))) or "",
        _value_fingerprint(_to_float(row.get("ecoli_mpn"))) or "",
    )


def _lab_results_fingerprint(group: pd.DataFrame) -> tuple[tuple[str, ...], ...]:
    parts: list[tuple[str, ...]] = []
    for _, row in group.iterrows():
        analyte = _text(row.get("analyte"))
        if analyte is None:
            continue
        lab_name = _text(row.get("lab_name")) or ""
        unit = _text(row.get("unit")) or ""
        method = _text(row.get("method")) or ""
        val, dl_lo, dl_hi = _lab_value_and_detection_limits(row)
        parts.append(
            (
                lab_name,
                analyte,
                unit,
                method,
                _value_fingerprint(val) or "",
                _value_fingerprint(dl_lo) or "",
                _value_fingerprint(dl_hi) or "",
            )
        )
    return tuple(sorted(parts))


def duplicate_group_key(group: pd.DataFrame) -> tuple[Any, ...]:
    """Identity for dedup: same spot, calendar day, field panel, and lab analyte panel."""
    head = group.iloc[0]
    return (
        _spot_key(head),
        _sample_calendar_day(head),
        _field_results_fingerprint(head),
        _lab_results_fingerprint(group),
    )


def dedupe_canonical_dataframe(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    """Drop sample visits that repeat the same spot, day, field, and lab results.

    Keeps the first ``sample_key`` encountered for each duplicate group.
    """
    if df.empty:
        return df, {"samples_in": 0, "samples_out": 0, "samples_removed": 0, "rows_in": 0, "rows_out": 0, "rows_removed": 0}

    work = df.copy()
    work["_sample_key_fill"] = work["sample_key"].astype(str)
    missing = work["sample_key"].isna() | (work["_sample_key_fill"].str.strip() == "")
    if missing.any():
        for idx in work.index[missing]:
            row = work.loc[idx]
            work.at[idx, "_sample_key_fill"] = (
                f"autogen|{_spot_key(row)}|{_sample_calendar_day(row)}|{_text(row.get('sample_label')) or 'na'}"
            )

    seen: dict[tuple[Any, ...], str] = {}
    keep_keys: set[str] = set()
    removed_keys: list[str] = []

    for sample_key, group in work.groupby("_sample_key_fill", sort=False):
        key = duplicate_group_key(group)
        if key in seen:
            removed_keys.append(str(sample_key))
        else:
            seen[key] = str(sample_key)
            keep_keys.add(str(sample_key))

    out = work[work["_sample_key_fill"].isin(keep_keys)].drop(columns=["_sample_key_fill"])
    stats = {
        "samples_in": int(work["_sample_key_fill"].nunique()),
        "samples_out": len(keep_keys),
        "samples_removed": len(removed_keys),
        "rows_in": len(df),
        "rows_out": len(out),
        "rows_removed": len(df) - len(out),
    }
    return out, stats
