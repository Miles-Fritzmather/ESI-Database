"""Agilent ICP-MS Quant exports.

Two header generations, one tidy table (`icpms_quant`):

- older: `Folder:` / `Sample:` / `Li / 7 [#3]`
- newer: `SampleName` / `Comment` / `88->88Sr[NG]`

`BLOD` becomes numeric null via `clean.to_numeric`. The simplified `Sr`/`Ca`/`Mg`/
`Na`/`K` columns on newer sheets are mg/L duplicates of the isotope channels and
are not melted, so cation charge stays in µg/L.
"""

from __future__ import annotations

import re

import pandas as pd

from ...contracts import Table
from .. import clean, locate
from ..base import Extractor, register
from ..workbook import CellRef, Workbook

ANALYTE_HEADER = re.compile(r"^([A-Za-z]{1,2})\s*/\s*(\d+)\s*\[#(\d+)\](?:__\d+)?$")
NG_ANALYTE_HEADER = re.compile(
    r"^(\d+)->(\d+)([A-Za-z]{1,2})\[([A-Za-z0-9]+)\](?:__\d+)?$"
)
SAMPLE_ID = re.compile(r"^(?:(\d+)_)?(.+)$")
BLANK_NAME = re.compile(r"\b(?:ms\s+)?blank\b", re.I)
METHOD_BLANK = re.compile(r"method\s+analysis", re.I)
MS_PREFIX = re.compile(r"^ms\s+", re.I)
REP_SUFFIX = re.compile(r"\s+rep(?:licate)?(?:\s*\d+)?$", re.I)
DATE_RANGE = re.compile(
    r"""
    ^\s*
    (?P<m1>\d{1,2})/(?P<d1>\d{1,2})
    (?:-(?:(?P<m2>\d{1,2})/)?(?P<d2>\d{1,2}))?
    [/-](?P<y>\d{4})
    \s*$
    """,
    re.VERBOSE,
)

# Excel serials that fall in 2020–2026; older integers are treated as lab codes.
_EXCEL_SERIAL_MIN = 43831
_EXCEL_SERIAL_MAX = 46000

META_MAP = {
    "folder:": "folder",
    "sample:": "sample_id",
    "misc info:": "misc_info",
    "date:": "run_date",
    "time:": "run_time",
    "als vial:": "als_vial",
    "method:": "method",
    "data:": "data_type",
}
NG_META_MAP = {
    "samplename": "sample_id",
    "comment": "misc_info",
    "date": "run_date",
    "acq.date-time": "acq_datetime",
    "acq date-time": "acq_datetime",
    "datafile": "folder",
    "vialnumber": "als_vial",
    "user dil.": "dilution_factor",
    "user dil": "dilution_factor",
    "totaldil.": "total_dilution",
    "totaldil": "total_dilution",
    "data:": "data_type",
    "data": "data_type",
    "collectiondate": "sample_date",
    "collection date": "sample_date",
}
QRSD_TYPE = re.compile(r"(?:^|[\s%])(?:q)?rsd(?:\b|$)", re.I)

# Newer Comment labels → names already used in the 2024 Quant export.
SITE_ALIASES = {
    "ec cp": "Elder Creek Convergence Pool",
    "ec s1": "Elder Spr 1",
    "ec s2": "Elder Spr 2",
    "ec head": "Elder Creek Head",
    "ps": "Pig Spring",
    "rcn w1": "RCNW-1",
    "rcn w3": "RCNW-3",
    "rcn water 3": "RCNW-3",
}

TIDY_COLUMNS = [
    "source_row",
    "folder",
    "sample_id",
    "sample_seq",
    "sample_label",
    "site",
    "sample_family",
    "is_blank",
    "misc_info",
    "sample_date",
    "run_date",
    "run_time",
    "als_vial",
    "dilution_factor",
    "total_dilution",
    "method",
    "data_type",
    "analyte",
    "mass",
    "channel",
    "channel_label",
    "value",
    "detected",
]
QUANT_UNITS = {"value": "µg/L"}
QUANT_LABELS = {
    "value": "Concentration",
    "sample_date": "Collection date",
    "run_date": "Analysis date",
    "site": "Site",
    "analyte": "Analyte",
    "dilution_factor": "User dilution",
    "total_dilution": "Total dilution",
}
QRSD_UNITS = {"value": "%"}
QRSD_LABELS = {
    "value": "QRSD",
    "sample_date": "Collection date",
    "run_date": "Analysis date",
    "site": "Site",
    "analyte": "Analyte",
}


def is_qrsd_data_type(value: object) -> bool:
    """True for QRSD / %RSD export blocks; Quant ppb is never RSD."""
    text = _as_label(value).lower()
    if "quant" in text:
        return False
    return bool(QRSD_TYPE.search(text))


def split_quant_qrsd(long: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Split a melted Quant export into concentration rows and QRSD rows."""
    empty = long.iloc[0:0].copy()
    if long.empty or "data_type" not in long.columns:
        return long, empty
    mask = long["data_type"].map(is_qrsd_data_type)
    if not mask.any():
        return long, empty
    return long.loc[~mask].copy(), long.loc[mask].copy()


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    return str(value).strip()


def ng_header_rows(grid: pd.DataFrame) -> list[int]:
    """Rows that carry both SampleName and an `88->88Sr[NG]`-style analyte header."""
    rows: list[int] = []
    for r in range(len(grid)):
        values = [_cell_text(v) for v in grid.iloc[r].tolist()]
        has_sample = any(re.fullmatch(r"SampleName", v, re.I) for v in values)
        has_analyte = any(NG_ANALYTE_HEADER.match(v) for v in values)
        if has_sample and has_analyte:
            rows.append(r)
    return rows


def _meta_key(name: object) -> str:
    return str(name).strip().lower()


def is_analyte_header(name: object) -> bool:
    text = str(name).strip()
    return bool(ANALYTE_HEADER.match(text) or NG_ANALYTE_HEADER.match(text))


def _as_label(value: object) -> str:
    """Excel well IDs arrive as floats (`5747313.0`); keep them as integer text."""
    if value is None:
        return ""
    try:
        if pd.isna(value):
            return ""
    except (TypeError, ValueError):
        pass
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, (int, float)) and float(value).is_integer():
        return str(int(value))
    return str(value).strip()


def parse_sample(sample_id: object) -> dict[str, object]:
    """Split `12_CWN BD` or `MS EC CP` into sequence, site, blank flag, and family."""
    text = _as_label(sample_id)
    match = SAMPLE_ID.match(text)
    seq = int(match.group(1)) if match and match.group(1) else pd.NA
    label = match.group(2).strip() if match else text
    lower = label.lower()
    is_blank = bool(BLANK_NAME.search(label) or METHOD_BLANK.search(label))

    if is_blank:
        site, family = "Blank", "blank"
    elif re.search(r"\bhow\b", lower):
        site, family = "CWN HOW", "cwn"
    elif re.search(r"\btrf\b", lower):
        site, family = "CWN TRF", "cwn"
    elif re.search(r"\bbd\b", lower) or lower.startswith("bd ") or "cwn rep" in lower:
        site, family = "CWN BD", "cwn"
    else:
        stripped = REP_SUFFIX.sub("", MS_PREFIX.sub("", label)).strip()
        site = SITE_ALIASES.get(stripped.lower(), stripped) or label
        family = "grab"

    return {
        "sample_seq": seq,
        "sample_label": label,
        "site": site,
        "is_blank": is_blank,
        "sample_family": family,
    }


def parse_sample_date(misc: object) -> pd.Timestamp:
    """Collection date from Misc Info: date ranges, or Excel serials in 2020–2026."""
    if misc is None or (isinstance(misc, float) and pd.isna(misc)):
        return pd.NaT
    if isinstance(misc, pd.Timestamp):
        return misc

    numeric = isinstance(misc, (int, float))
    digit_string = isinstance(misc, str) and re.fullmatch(r"\d+(?:\.\d+)?", misc.strip())
    if numeric or digit_string:
        serial = float(misc)
        if _EXCEL_SERIAL_MIN <= serial <= _EXCEL_SERIAL_MAX:
            return pd.Timestamp("1899-12-30") + pd.Timedelta(days=serial)
        return pd.NaT

    text = str(misc).strip()
    match = DATE_RANGE.match(text)
    if match is None:
        return pd.to_datetime(text, errors="coerce")

    year = int(match.group("y"))
    if year > 2100:  # observed typo: 12/6-8/3023
        year -= 1000
    try:
        return pd.Timestamp(year=year, month=int(match.group("m1")), day=int(match.group("d1")))
    except ValueError:
        return pd.NaT


def _dedupe_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Melt requires unique names; repeated ICP-MS header blocks reuse labels."""
    seen: dict[str, int] = {}
    names: list[str] = []
    for col in df.columns:
        base = str(col)
        n = seen.get(base, 0)
        seen[base] = n + 1
        names.append(base if n == 0 else f"{base}__{n + 1}")
    out = df.copy()
    out.columns = names
    return out


def _finalize_quant(long: pd.DataFrame, *, site_from: str) -> pd.DataFrame:
    """Attach site metadata and emit the shared tidy column set."""
    if site_from in long.columns:
        parts = long[site_from].map(parse_sample).apply(pd.Series)
    else:
        parts = pd.DataFrame()
    if not parts.empty:
        long = pd.concat([long, parts], axis=1)
        long["sample_seq"] = pd.to_numeric(long["sample_seq"], errors="coerce").astype("Int64")
        long["is_blank"] = long["is_blank"].astype(bool)

    if "misc_info" in long.columns:
        from_misc = long["misc_info"].map(parse_sample_date)
        long["misc_info"] = long["misc_info"].astype("string")
    else:
        from_misc = pd.Series(pd.NaT, index=long.index)

    if "sample_date" in long.columns:
        existing = pd.to_datetime(long["sample_date"], errors="coerce")
        long["sample_date"] = existing.fillna(from_misc)
    else:
        long["sample_date"] = from_misc

    if "acq_datetime" in long.columns:
        acq = pd.to_datetime(long["acq_datetime"], errors="coerce", format="mixed")
        long["run_date"] = acq
        times = acq.dt.strftime("%H:%M").where(acq.notna())
        if "run_time" in long.columns:
            long["run_time"] = long["run_time"].where(long["run_time"].notna(), times)
        else:
            long["run_time"] = times
    elif "run_date" in long.columns:
        long["run_date"] = pd.to_datetime(long["run_date"], errors="coerce", format="mixed")

    for col in ("als_vial", "dilution_factor", "total_dilution"):
        if col in long.columns:
            long[col] = pd.to_numeric(long[col], errors="coerce")

    for col in TIDY_COLUMNS:
        if col not in long.columns:
            long[col] = pd.NA

    # Mixed Excel types (time objects, duplicated vial numbers in Method:) must be
    # uniform before parquet, especially after concatenating the two header generations.
    for col in ("folder", "method", "data_type", "run_time"):
        text = long[col].map(_as_label).astype("string")
        long[col] = text.mask(text.eq(""), pd.NA)

    return long[TIDY_COLUMNS].reset_index(drop=True)


def wide_to_long(wide: pd.DataFrame, *, header_row: int = 0) -> pd.DataFrame:
    """Melt older `Li / 7 [#3]` analyte columns; BLOD/non-numeric tokens become null."""
    frame = _dedupe_columns(wide)
    analyte_cols = [c for c in frame.columns if ANALYTE_HEADER.match(str(c).strip())]
    if not analyte_cols:
        raise ValueError("no ICP-MS analyte headers (expected e.g. 'Li / 7 [#3]')")

    if "source_row" not in frame.columns:
        frame.insert(0, "source_row", range(header_row + 2, header_row + 2 + len(frame)))

    id_cols = [c for c in frame.columns if c not in analyte_cols]
    long = frame.melt(id_vars=id_cols, value_vars=analyte_cols, var_name="channel_label", value_name="value")

    parsed = long["channel_label"].astype("string").str.strip().str.extract(ANALYTE_HEADER)
    long["analyte"] = parsed[0]
    long["mass"] = pd.to_numeric(parsed[1], errors="coerce").astype("Int64")
    long["channel"] = pd.to_numeric(parsed[2], errors="coerce").astype("Int64")
    long["value"] = clean.to_numeric(long["value"])
    long["detected"] = long["value"].notna()

    rename = {
        c: META_MAP[str(c).strip().lower()]
        for c in id_cols
        if str(c).strip().lower() in META_MAP
    }
    long = long.rename(columns=rename)
    return _finalize_quant(long, site_from="sample_id")


def wide_to_long_ng(wide: pd.DataFrame, *, header_row: int = 0) -> pd.DataFrame:
    """Melt newer `88->88Sr[NG]` channels; skip the mg/L Sr/Ca/Mg/Na/K duplicates."""
    frame = _dedupe_columns(wide)
    analyte_cols = [c for c in frame.columns if NG_ANALYTE_HEADER.match(str(c).strip())]
    if not analyte_cols:
        raise ValueError("no ICP-MS analyte headers (expected e.g. '88->88Sr[NG]')")

    if "source_row" not in frame.columns:
        frame.insert(0, "source_row", range(header_row + 2, header_row + 2 + len(frame)))

    id_cols = [c for c in frame.columns if c not in analyte_cols]
    long = frame.melt(id_vars=id_cols, value_vars=analyte_cols, var_name="channel_label", value_name="value")

    parsed = long["channel_label"].astype("string").str.strip().str.extract(NG_ANALYTE_HEADER)
    long["analyte"] = parsed[2]
    long["mass"] = pd.to_numeric(parsed[1], errors="coerce").astype("Int64")
    long["channel"] = pd.Series(pd.NA, index=long.index, dtype="Int64")
    long["value"] = clean.to_numeric(long["value"])
    long["detected"] = long["value"].notna()

    rename = {
        c: NG_META_MAP[_meta_key(c)]
        for c in id_cols
        if _meta_key(c) in NG_META_MAP
    }
    long = long.rename(columns=rename)
    return _finalize_quant(long, site_from="misc_info")


@register("icpms_quant")
class IcpmsQuantExtractor(Extractor):
    sheet_pattern = ".*"
    required_columns = ("sample_id", "analyte", "mass", "value")
    anchor = r"^\s*Folder:\s*$"

    def applies_to(self, wb: Workbook) -> bool:
        for sheet in wb.sheet_names:
            grid = wb.filled_grid(sheet)
            if locate.find(grid, self.anchor, required=False) is None:
                continue
            if locate.find(grid, ANALYTE_HEADER, required=False) is not None:
                return True
        return False

    def extract(self, wb: Workbook) -> list[Table]:
        tables: list[Table] = []
        for sheet in wb.sheet_names:
            grid = wb.filled_grid(sheet)
            anchor = locate.find(grid, self.anchor, required=False)
            if anchor is None or locate.find(grid, ANALYTE_HEADER, required=False) is None:
                continue

            block = locate.block_below(grid, anchor, skip=0, stop_on_blank_rows=1)
            wide = block.to_frame(header_rows=1)
            wide = clean.drop_empty(wide)
            long = wide_to_long(wide, header_row=block.top)

            tables.append(
                self.emit(
                    long,
                    wb=wb,
                    sheet=sheet,
                    name="icpms_quant",
                    cell_range=block.a1,
                    units=QUANT_UNITS,
                    labels=QUANT_LABELS,
                    source_sheet=sheet,
                )
            )
        return tables


@register("icpms_quant_ng")
class IcpmsQuantNgExtractor(Extractor):
    """Newer Agilent Quant exports: SampleName / Comment / `88->88Sr[NG]`."""

    sheet_pattern = ".*"
    required_columns = ("sample_id", "analyte", "mass", "value")
    anchor = r"^\s*SampleName\s*$"

    def applies_to(self, wb: Workbook) -> bool:
        for sheet in wb.sheet_names:
            grid = wb.filled_grid(sheet)
            if locate.find(grid, self.anchor, required=False) is None:
                continue
            if locate.find(grid, NG_ANALYTE_HEADER, required=False) is not None:
                return True
        return False

    def extract(self, wb: Workbook) -> list[Table]:
        tables: list[Table] = []
        for sheet in wb.sheet_names:
            grid = wb.filled_grid(sheet)
            headers = ng_header_rows(grid)
            if not headers:
                continue

            longs: list[pd.DataFrame] = []
            ranges: list[str] = []
            for i, header_row in enumerate(headers):
                limit = headers[i + 1] if i + 1 < len(headers) else len(grid)
                block = locate.block_below(
                    grid.iloc[:limit].copy(),
                    CellRef(header_row, 0),
                    skip=0,
                    stop_on_blank_rows=1,
                )
                wide = clean.drop_empty(block.to_frame(header_rows=1))
                if wide.empty:
                    continue
                longs.append(wide_to_long_ng(wide, header_row=block.top))
                ranges.append(block.a1)
            if not longs:
                continue

            long = pd.concat(longs, ignore_index=True)
            quant, qrsd = split_quant_qrsd(long)
            cell_range = ";".join(ranges)
            if not quant.empty:
                tables.append(
                    self.emit(
                        quant,
                        wb=wb,
                        sheet=sheet,
                        name="icpms_quant",
                        cell_range=cell_range,
                        units=QUANT_UNITS,
                        labels=QUANT_LABELS,
                        source_sheet=sheet,
                    )
                )
            if not qrsd.empty:
                tables.append(
                    self.emit(
                        qrsd,
                        wb=wb,
                        sheet=sheet,
                        name="icpms_quant_qrsd",
                        cell_range=cell_range,
                        units=QRSD_UNITS,
                        labels=QRSD_LABELS,
                        source_sheet=sheet,
                    )
                )
        return tables
