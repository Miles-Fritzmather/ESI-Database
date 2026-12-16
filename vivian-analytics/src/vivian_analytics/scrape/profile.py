"""Bounded structural profiling for unfamiliar Excel workbooks.

This is reconnaissance, not semantic extraction.  It records workbook and
sheet dimensions, occupied row blocks, formula/error counts, and likely header
rows without pretending to know which scientific values matter yet.

Excel files sometimes carry formatting down to row 1,048,576.  Every scan is
therefore bounded and reports when a declared worksheet dimension was clipped.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import date, datetime, time
from typing import Any

import pandas as pd
from openpyxl.utils import get_column_letter

from .workbook import Workbook

PROFILE_TABLE_COLUMNS = {
    "workbook_profile": [
        "source_file",
        "source_path",
        "file_size_bytes",
        "sheet_count",
        "non_empty_cells_scanned",
        "formula_cells_scanned",
        "error_cells_scanned",
        "sheets_with_truncated_scan",
    ],
    "sheet_profile": [
        "source_file",
        "sheet",
        "sheet_index",
        "sheet_state",
        "declared_dimension",
        "declared_rows",
        "declared_columns",
        "scanned_rows",
        "scanned_columns",
        "scan_truncated_rows",
        "scan_truncated_columns",
        "content_range_scanned",
        "content_min_row",
        "content_max_row",
        "content_min_column",
        "content_max_column",
        "non_empty_cells_scanned",
        "formula_cells_scanned",
        "error_cells_scanned",
        "merged_range_count",
        "row_block_count",
        "header_candidate_count",
        "primary_header_row",
        "primary_header_signature",
        "shape",
    ],
    "header_profile": [
        "source_file",
        "sheet",
        "row",
        "filled_cells",
        "text_cells",
        "numeric_cells",
        "known_label_hits",
        "repeat_count",
        "signature",
        "preview",
        "labels_json",
    ],
    "row_block_profile": [
        "source_file",
        "sheet",
        "block_index",
        "start_row",
        "end_row",
        "row_count",
        "max_filled_cells",
        "header_rows",
    ],
}

_HEADER_TOKEN = re.compile(
    r"(?:^|\b)(?:folder|data\s*file|sample(?:\s*name|\s*id)?|site|region|date|time|type|"
    r"comment|misc|vial|method|data|lab\s*id|analysis|notes?)(?:\b|:)",
    re.I,
)
_SPACE = re.compile(r"\s+")


def profile_workbook(
    wb: Workbook,
    *,
    max_rows: int = 5_000,
    max_columns: int = 500,
    max_header_candidates: int = 20,
) -> dict[str, pd.DataFrame]:
    """Profile every sheet in ``wb`` and return four tidy inventory tables."""
    if max_rows < 1 or max_columns < 1 or max_header_candidates < 1:
        raise ValueError("profile scan limits must be positive integers")

    source_file = wb.path.name
    sheet_records: list[dict[str, Any]] = []
    header_records: list[dict[str, Any]] = []
    block_records: list[dict[str, Any]] = []

    for sheet_index, sheet in enumerate(wb.sheet_names):
        profile, headers, blocks = _profile_sheet(
            wb,
            sheet,
            source_file=source_file,
            sheet_index=sheet_index,
            max_rows=max_rows,
            max_columns=max_columns,
            max_header_candidates=max_header_candidates,
        )
        sheet_records.append(profile)
        header_records.extend(headers)
        block_records.extend(blocks)

    workbook_record = {
        "source_file": source_file,
        "source_path": str(wb.path),
        "file_size_bytes": wb.path.stat().st_size,
        "sheet_count": len(sheet_records),
        "non_empty_cells_scanned": sum(r["non_empty_cells_scanned"] for r in sheet_records),
        "formula_cells_scanned": sum(r["formula_cells_scanned"] for r in sheet_records),
        "error_cells_scanned": sum(r["error_cells_scanned"] for r in sheet_records),
        "sheets_with_truncated_scan": sum(
            bool(r["scan_truncated_rows"] or r["scan_truncated_columns"]) for r in sheet_records
        ),
    }

    records = {
        "workbook_profile": [workbook_record],
        "sheet_profile": sheet_records,
        "header_profile": header_records,
        "row_block_profile": block_records,
    }
    return {
        name: pd.DataFrame.from_records(records[name], columns=columns)
        for name, columns in PROFILE_TABLE_COLUMNS.items()
    }


def _profile_sheet(
    wb: Workbook,
    sheet: str,
    *,
    source_file: str,
    sheet_index: int,
    max_rows: int,
    max_columns: int,
    max_header_candidates: int,
) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]]]:
    ws = wb.worksheet(sheet, formulas=True)
    declared_rows = ws.max_row
    declared_columns = ws.max_column
    scanned_rows = min(declared_rows, max_rows)
    scanned_columns = min(declared_columns, max_columns)

    row_stats: list[dict[str, Any]] = []
    non_empty = formulas = errors = 0
    min_row = min_col = None
    max_content_row = max_content_col = None

    for row_number, row in enumerate(
        ws.iter_rows(min_row=1, max_row=scanned_rows, max_col=scanned_columns), start=1
    ):
        labels: dict[int, str] = {}
        text_cells = numeric_cells = 0
        for column_number, cell in enumerate(row, start=1):
            if cell.value is None:
                continue
            labels[column_number] = _cell_text(cell.value)
            non_empty += 1
            min_row = row_number if min_row is None else min(min_row, row_number)
            min_col = column_number if min_col is None else min(min_col, column_number)
            max_content_row = row_number
            max_content_col = (
                column_number if max_content_col is None else max(max_content_col, column_number)
            )
            if cell.data_type == "f":
                formulas += 1
            elif cell.data_type == "e":
                errors += 1
            elif _is_number(cell.value):
                numeric_cells += 1
            elif not isinstance(cell.value, (datetime, date, time)):
                text_cells += 1

        row_stats.append(
            {
                "row": row_number,
                "filled": len(labels),
                "text": text_cells,
                "numeric": numeric_cells,
                "labels": labels,
            }
        )

    candidates = _header_candidates(row_stats)
    signature_counts = Counter(c["signature"] for c in candidates)
    candidates = candidates[:max_header_candidates]
    headers = [
        {
            "source_file": source_file,
            "sheet": sheet,
            "row": candidate["row"],
            "filled_cells": candidate["filled"],
            "text_cells": candidate["text"],
            "numeric_cells": candidate["numeric"],
            "known_label_hits": candidate["known_label_hits"],
            "repeat_count": signature_counts[candidate["signature"]],
            "signature": candidate["signature"],
            "preview": candidate["preview"],
            "labels_json": candidate["labels_json"],
        }
        for candidate in candidates
    ]

    raw_blocks = _row_blocks(row_stats)
    header_rows = {candidate["row"] for candidate in candidates}
    blocks = [
        {
            "source_file": source_file,
            "sheet": sheet,
            "block_index": index,
            "start_row": start,
            "end_row": end,
            "row_count": end - start + 1,
            "max_filled_cells": max(row_stats[row - 1]["filled"] for row in range(start, end + 1)),
            "header_rows": json.dumps(sorted(row for row in header_rows if start <= row <= end)),
        }
        for index, (start, end) in enumerate(raw_blocks, start=1)
    ]

    content_range = _content_range(min_row, min_col, max_content_row, max_content_col)
    repeated_headers = any(count > 1 for count in signature_counts.values())
    shape = _shape(non_empty, candidates, raw_blocks, repeated_headers)
    primary = candidates[0] if candidates else None
    profile = {
        "source_file": source_file,
        "sheet": sheet,
        "sheet_index": sheet_index,
        "sheet_state": ws.sheet_state,
        "declared_dimension": ws.calculate_dimension(),
        "declared_rows": declared_rows,
        "declared_columns": declared_columns,
        "scanned_rows": scanned_rows,
        "scanned_columns": scanned_columns,
        "scan_truncated_rows": declared_rows > scanned_rows,
        "scan_truncated_columns": declared_columns > scanned_columns,
        "content_range_scanned": content_range,
        "content_min_row": min_row,
        "content_max_row": max_content_row,
        "content_min_column": min_col,
        "content_max_column": max_content_col,
        "non_empty_cells_scanned": non_empty,
        "formula_cells_scanned": formulas,
        "error_cells_scanned": errors,
        "merged_range_count": len(ws.merged_cells.ranges),
        "row_block_count": len(blocks),
        "header_candidate_count": len(candidates),
        "primary_header_row": primary["row"] if primary else None,
        "primary_header_signature": primary["signature"] if primary else None,
        "shape": shape,
    }
    return profile, headers, blocks


def _header_candidates(row_stats: list[dict[str, Any]]) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for index, row in enumerate(row_stats):
        if row["filled"] < 3 or row["text"] < 2:
            continue
        texts = list(row["labels"].values())
        known_hits = sum(bool(_HEADER_TOKEN.search(value)) for value in texts)
        next_row = row_stats[index + 1] if index + 1 < len(row_stats) else None
        followed_by_values = bool(
            next_row
            and next_row["filled"] >= 2
            and next_row["numeric"] >= max(2, next_row["filled"] // 2)
        )
        text_ratio = row["text"] / row["filled"]
        # Instrument data rows often contain the literal value "Sample" in a
        # type column.  Require the row itself to be mostly labels so those
        # records do not masquerade as headers.
        if text_ratio < 0.5:
            continue
        if not known_hits and not (text_ratio >= 0.6 and followed_by_values):
            continue
        normalized = [
            f"{column}:{_normalize_label(value)}" for column, value in row["labels"].items()
        ]
        signature = hashlib.sha1("|".join(normalized).encode()).hexdigest()[:12]
        label_map = {
            get_column_letter(column): value for column, value in row["labels"].items()
        }
        candidates.append(
            {
                **row,
                "known_label_hits": known_hits,
                "signature": signature,
                "preview": " | ".join(texts[:12]),
                "labels_json": json.dumps(label_map, ensure_ascii=False),
            }
        )
    return candidates


def _row_blocks(row_stats: list[dict[str, Any]]) -> list[tuple[int, int]]:
    blocks: list[tuple[int, int]] = []
    start = None
    for row in row_stats:
        if row["filled"] and start is None:
            start = row["row"]
        elif not row["filled"] and start is not None:
            blocks.append((start, row["row"] - 1))
            start = None
    if start is not None:
        blocks.append((start, row_stats[-1]["row"]))
    return blocks


def _shape(
    non_empty: int,
    candidates: list[dict[str, Any]],
    blocks: list[tuple[int, int]],
    repeated_headers: bool,
) -> str:
    if not non_empty:
        return "empty"
    if repeated_headers or len(blocks) > 3:
        return "sectioned"
    if candidates:
        return "tabular"
    return "sparse_or_unclassified"


def _cell_text(value: Any) -> str:
    text = value.isoformat() if isinstance(value, (datetime, date, time)) else str(value)
    return _SPACE.sub(" ", text).strip()[:500]


def _normalize_label(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _content_range(
    min_row: int | None,
    min_col: int | None,
    max_row: int | None,
    max_col: int | None,
) -> str | None:
    if None in {min_row, min_col, max_row, max_col}:
        return None
    return f"{get_column_letter(min_col)}{min_row}:{get_column_letter(max_col)}{max_row}"
