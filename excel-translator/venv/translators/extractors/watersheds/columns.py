"""Long-form row every watershed extractor emits, and which SQL table each field lands in.

An extractor reads one Excel sheet and melts it into this shape. One spreadsheet
sample becomes many rows: the site, sample, and field columns repeat, and each
chemistry column becomes its own ``lab_results`` row (``analyte`` / ``value`` /
``unit``). ``sql_injector.populate_database`` then splits each row:

    sites             site_name, site_code_raw, latitude, longitude, watershed
    samples           sample_datetime, sample_label, sample_key, comments, samplers
    field_results     ph, temperature_c, conductivity_us, tds_mgl, alkalinity_meq,
                      total_coliform_mpn, ecoli_mpn
    labs              lab_name
    lab_submissions   date_submitted, date_results_received, report_reference
    lab_results       analyte, value, unit, detection_limit_lower,
                      detection_limit_upper, method

``site_code_raw`` and ``samplers`` are optional. Injection uses them when the
extractor filled them in; sources with no site code (Boggy) leave ``site_code_raw``
empty and match the registry by coordinates instead.

How to read an extractor module
-------------------------------
The constants at the top of the module are the scrape map: sheet name, which
source columns are copied onto the sample, which are melted into lab results,
and which are ignored. Special cases (row filters, coordinate formats, renamed
analytes, site-code overrides) are the next block, not buried in the melt loop.
"""

from __future__ import annotations

import re

import pandas as pd  # type: ignore


SITE_FIELDS = [
    "site_name",
    "site_code_raw",
    "latitude",
    "longitude",
    "watershed",
]
SAMPLE_FIELDS = [
    "sample_datetime",
    "sample_label",
    "sample_key",
    "comments",
    "samplers",
]
FIELD_RESULT_FIELDS = [
    "ph",
    "temperature_c",
    "conductivity_us",
    "tds_mgl",
    "alkalinity_meq",
    "total_coliform_mpn",
    "ecoli_mpn",
]
LAB_SUBMISSION_FIELDS = [
    "lab_name",
    "date_submitted",
    "date_results_received",
    "report_reference",
]
LAB_RESULT_FIELDS = [
    "analyte",
    "value",
    "unit",
    "detection_limit_lower",
    "detection_limit_upper",
    "method",
]

CANONICAL_COLUMNS = [
    *SITE_FIELDS,
    *SAMPLE_FIELDS,
    *FIELD_RESULT_FIELDS,
    *LAB_SUBMISSION_FIELDS,
    *LAB_RESULT_FIELDS,
]


def normalize_text(value):
    if pd.isna(value):
        return None
    text = str(value).strip()
    return text if text else None


def coerce_numeric(val, *, strip_percent: bool = True, blank_tokens: frozenset[str] = frozenset()):
    """Number, or a ``<`` / ``>`` detection-limit string. Anything else is None.

    ``strip_percent`` drops a trailing ``%`` (Boggy charge-balance cells).
    ``blank_tokens`` treats labels like ``ND`` / ``BDL`` as missing (Christian Supp).
    """
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if isinstance(val, float) and pd.isna(val):
            return None
        return float(val)
    if isinstance(val, str):
        s = val.strip().replace(",", "")
        if strip_percent:
            s = s.rstrip("%")
        if not s or s.upper() in blank_tokens:
            return None
        if re.match(r"^[<>]\s*[\d.\-+eE]", s):
            return s
        try:
            return float(s)
        except ValueError:
            return None
    return None


def slug_header(header: str) -> str:
    """Excel header -> analyte name (``Ca (ppm)`` -> ``ca_ppm``)."""
    s = str(header).lower()
    s = re.sub(r"[^\w]+", "_", s)
    return re.sub(r"_+", "_", s).strip("_")[:120] or "unknown"


def append_result(rows: list[dict], base: dict, *, analyte: str, value, unit: str | None, **overrides) -> bool:
    """Append one lab_results row. Returns False when ``value`` is missing."""
    if value is None:
        return False
    row = {**base, "analyte": analyte, "value": value, "unit": unit}
    if overrides:
        row.update(overrides)
    rows.append(row)
    return True


def append_blank(rows: list[dict], base: dict, **overrides) -> None:
    """Keep a sample that had no chemistry, so the visit still lands in the database."""
    row = {**base, "analyte": None, "value": None, "unit": None}
    if overrides:
        row.update(overrides)
    rows.append(row)


def to_canonical_frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame(rows).reindex(columns=CANONICAL_COLUMNS)
