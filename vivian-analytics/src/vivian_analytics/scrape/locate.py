"""Layout primitives: find things in a grid instead of hardcoding cells.

Spreadsheets drift — a row gets inserted, a title gets reworded, a block moves
two columns right. Extractors should anchor on *content* (a label you can see
in the sheet) and read relative to it. These are the building blocks for that.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from re import Pattern

import pandas as pd

from .workbook import CellRef


def _rx(pattern: str | Pattern[str]) -> Pattern[str]:
    return pattern if isinstance(pattern, re.Pattern) else re.compile(pattern, re.I)


def _text(value) -> str:
    """Cell value as trimmed text. NaN/None/NaT all read as empty."""
    if value is None or (isinstance(value, float) and value != value):
        return ""
    if value is pd.NA or value is pd.NaT:
        return ""
    return str(value).strip()


def find_all(grid: pd.DataFrame, pattern: str | Pattern[str]) -> list[CellRef]:
    """Every cell whose text matches `pattern`, in reading order."""
    rx = _rx(pattern)
    hits: list[CellRef] = []
    for r in range(len(grid)):
        for c in range(grid.shape[1]):
            if rx.search(_text(grid.iat[r, c])):
                hits.append(CellRef(r, c))
    return hits


def find(grid: pd.DataFrame, pattern: str | Pattern[str], *, required: bool = True) -> CellRef | None:
    """First cell matching `pattern`."""
    hits = find_all(grid, pattern)
    if hits:
        return hits[0]
    if required:
        raise LookupError(f"no cell matching {getattr(pattern, 'pattern', pattern)!r}")
    return None


def find_header_row(
    grid: pd.DataFrame,
    *,
    must_contain: Iterable[str] = (),
    min_filled: int = 3,
    search_rows: int = 40,
) -> int:
    """Index of the row that looks like the header of the main table.

    Heuristic: the first row with `min_filled` non-empty, mostly-text cells
    that also contains every string in `must_contain`.
    """
    wanted = [_rx(re.escape(m)) for m in must_contain]
    for r in range(min(search_rows, len(grid))):
        values = [_text(v) for v in grid.iloc[r].tolist()]
        filled = [v for v in values if v]
        if len(filled) < min_filled:
            continue
        texty = sum(1 for v in filled if not _is_number(v))
        if texty < len(filled) * 0.6:
            continue
        if all(any(rx.search(v) for v in values) for rx in wanted):
            return r
    raise LookupError(f"no header row found (must_contain={list(must_contain)})")


@dataclass(frozen=True)
class Block:
    """A rectangular region of a grid, resolved to a DataFrame on demand."""

    grid: pd.DataFrame
    top: int
    left: int
    bottom: int   # exclusive
    right: int    # exclusive

    @property
    def a1(self) -> str:
        return f"{CellRef(self.top, self.left).a1}:{CellRef(self.bottom - 1, self.right - 1).a1}"

    def values(self) -> pd.DataFrame:
        return self.grid.iloc[self.top : self.bottom, self.left : self.right].reset_index(drop=True)

    def to_frame(self, *, header_rows: int = 1) -> pd.DataFrame:
        """Block as a DataFrame, using its first `header_rows` rows as columns."""
        raw = self.values()
        if header_rows <= 0:
            return raw
        head = raw.iloc[:header_rows]
        body = raw.iloc[header_rows:].reset_index(drop=True)
        if header_rows == 1:
            body.columns = [_text(v) for v in head.iloc[0]]
        else:  # stacked headers -> "Outer / Inner"
            head = head.ffill(axis=1)
            body.columns = [
                " / ".join(p for p in (_text(head.iat[i, c]) for i in range(header_rows)) if p)
                for c in range(raw.shape[1])
            ]
        return body


def block_below(
    grid: pd.DataFrame,
    anchor: CellRef,
    *,
    width: int | None = None,
    stop_pattern: str | Pattern[str] | None = None,
    stop_on_blank_rows: int = 1,
    skip: int = 0,
) -> Block:
    """The rectangle starting `skip` rows under `anchor`, ending at the first
    run of `stop_on_blank_rows` empty rows (or a row matching `stop_pattern`)."""
    stop_rx = _rx(stop_pattern) if stop_pattern else None
    top = anchor.row + skip
    left = anchor.col
    right = grid.shape[1] if width is None else min(left + width, grid.shape[1])

    blanks = 0
    row = top
    last_content = top - 1
    while row < len(grid):
        cells = [_text(v) for v in grid.iloc[row, left:right].tolist()]
        if stop_rx and any(stop_rx.search(v) for v in cells):
            break
        if not any(cells):
            blanks += 1
            if blanks >= stop_on_blank_rows:
                break
        else:
            blanks = 0
            last_content = row
        row += 1

    bottom = last_content + 1
    if width is None:
        right = left + _last_used_col(grid, top, bottom, left, right)
    return Block(grid, top, left, max(bottom, top + 1), max(right, left + 1))


def _last_used_col(grid: pd.DataFrame, top: int, bottom: int, left: int, right: int) -> int:
    used = 0
    for c in range(left, right):
        if any(_text(v) for v in grid.iloc[top:bottom, c].tolist()):
            used = c - left + 1
    return max(used, 1)


def _is_number(text: str) -> bool:
    return bool(re.fullmatch(r"[-+(]?[\d,.\s]*\d[\d,.\s]*\)?%?", text))
