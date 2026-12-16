"""Value-level cleaning: spreadsheet text -> typed pandas columns.

Kept separate from `locate` so that "where is the data" and "what does the data
mean" stay independently testable.
"""

from __future__ import annotations

import re

import pandas as pd

# Strings Excel users type when they mean "no value".
NULL_TOKENS = {
    "",
    "-",
    "--",
    "—",
    "–",
    "n/a",
    "na",
    "n.a.",
    "nil",
    "none",
    "tbd",
    "#n/a",
    "#div/0!",
    "#ref!",
    "blod",  # Below Limit of Detection — missing, not zero
}

_FOOTNOTE = re.compile(r"\s*[\*†‡]+\s*$|\s*\(\d+\)\s*$|\s*\[\d+\]\s*$")
_WS = re.compile(r"\s+")


def normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """snake_case, footnote-free, de-duplicated column names."""
    seen: dict[str, int] = {}
    names: list[str] = []
    for col in df.columns:
        base = _WS.sub("_", _FOOTNOTE.sub("", str(col)).strip().lower())
        base = re.sub(r"[^\w]+", "_", base).strip("_") or "unnamed"
        n = seen.get(base, 0)
        seen[base] = n + 1
        names.append(base if n == 0 else f"{base}_{n+1}")
    out = df.copy()
    out.columns = names
    return out


def strip_footnotes(series: pd.Series) -> pd.Series:
    return series.astype("string").str.replace(_FOOTNOTE, "", regex=True).str.strip()


def to_numeric(series: pd.Series, *, percent: bool = False) -> pd.Series:
    """Parse Excel-flavoured numbers: '1,234', '(56)' negatives, '12%', '$3.4'."""
    text = (
        series.astype("string")
        .str.strip()
        .str.replace(r"^\((.*)\)$", r"-\1", regex=True)     # accounting negatives
        .str.replace(r"[,$\s ]", "", regex=True)
        .str.rstrip("%")
    )
    text = text.mask(text.str.lower().isin(NULL_TOKENS))
    out = pd.to_numeric(text, errors="coerce")
    return out / 100.0 if percent else out


def to_datetime(series: pd.Series, *, dayfirst: bool = False, format: str | None = None) -> pd.Series:
    return pd.to_datetime(series, errors="coerce", dayfirst=dayfirst, format=format)


def drop_empty(df: pd.DataFrame, *, how: str = "all") -> pd.DataFrame:
    """Drop fully-empty rows and columns, plus unnamed spacer columns."""
    out = df.dropna(axis=0, how=how).dropna(axis=1, how="all")
    keep = [c for c in out.columns if not re.fullmatch(r"unnamed(_\d+)?", str(c))]
    return out[keep].reset_index(drop=True)


def drop_total_rows(df: pd.DataFrame, column: str, pattern: str = r"^\s*(?:grand\s+)?total") -> pd.DataFrame:
    """Totals belong to `analyze`, not to the scrape — recompute, don't inherit."""
    mask = df[column].astype("string").str.contains(pattern, case=False, na=False, regex=True)
    return df.loc[~mask].reset_index(drop=True)


def coerce(df: pd.DataFrame, schema: dict[str, str]) -> pd.DataFrame:
    """Apply a {column: kind} schema. kind in {num, pct, date, str, cat}."""
    out = df.copy()
    for col, kind in schema.items():
        if col not in out.columns:
            continue
        if kind == "num":
            out[col] = to_numeric(out[col])
        elif kind == "pct":
            out[col] = to_numeric(out[col], percent=True)
        elif kind == "date":
            out[col] = to_datetime(out[col])
        elif kind == "cat":
            out[col] = strip_footnotes(out[col]).astype("category")
        elif kind == "str":
            out[col] = strip_footnotes(out[col])
    return out


def require_columns(df: pd.DataFrame, columns: list[str], *, context: str = "") -> None:
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise ValueError(f"{context or 'table'} is missing columns {missing}; got {list(df.columns)}")
