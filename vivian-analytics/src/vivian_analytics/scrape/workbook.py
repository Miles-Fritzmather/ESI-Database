"""Raw workbook access.

Everything the extractors see goes through here. A sheet is exposed as a
*grid*: a 0-indexed DataFrame of raw cell values with no header inference at
all. Header detection is `locate`'s job, not pandas'.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CellRef:
    row: int   # 0-indexed grid row
    col: int   # 0-indexed grid column

    @property
    def a1(self) -> str:
        return f"{get_column_letter(self.col + 1)}{self.row + 1}"


class Workbook:
    """Lazy, cached access to one .xlsx file."""

    def __init__(self, path: str | Path, *, data_only: bool = True) -> None:
        self.path = Path(path)
        self._data_only = data_only

    @cached_property
    def _wb(self):
        return load_workbook(self.path, data_only=self._data_only, read_only=False)

    @cached_property
    def _formula_wb(self):
        """A formula-preserving view used by structural inspection.

        Normal extraction reads cached formula results (`data_only=True`).  A
        profiler needs the formulas themselves so it can count and classify
        them.  Keep the second workbook lazy because most extractors never need
        it.
        """
        if not self._data_only:
            return self._wb
        return load_workbook(self.path, data_only=False, read_only=False)

    @property
    def sheet_names(self) -> list[str]:
        return list(self._wb.sheetnames)

    def has_sheet(self, name: str) -> bool:
        return name in self._wb.sheetnames

    def match_sheets(self, pattern: str) -> list[str]:
        """Sheet names matching a regex — workbooks rename tabs year to year."""
        import re

        rx = re.compile(pattern, re.I)
        return [s for s in self.sheet_names if rx.search(s)]

    def worksheet(self, sheet: str, *, formulas: bool = False):
        """Return a worksheet, optionally preserving formula expressions."""
        book = self._formula_wb if formulas else self._wb
        return book[sheet]

    def grid(self, sheet: str) -> pd.DataFrame:
        """Sheet as a raw 0-indexed DataFrame. Merged cells are NOT filled."""
        ws = self._wb[sheet]
        rows = [[c.value for c in row] for row in ws.iter_rows()]
        return pd.DataFrame(rows) if rows else pd.DataFrame()

    def filled_grid(self, sheet: str) -> pd.DataFrame:
        """Grid with every merged range broadcast to all its cells.

        Merged header cells are the single most common source of misaligned
        scrapes; do this before locating headers.
        """
        grid = self.grid(sheet)
        for rng in self._wb[sheet].merged_cells.ranges:
            r0, r1 = rng.min_row - 1, rng.max_row - 1
            c0, c1 = rng.min_col - 1, rng.max_col - 1
            if r0 >= len(grid) or c0 >= grid.shape[1]:
                continue
            value = grid.iat[r0, c0]
            grid.iloc[r0 : r1 + 1, c0 : c1 + 1] = value
        return grid

    def close(self) -> None:
        formula_book = self.__dict__.get("_formula_wb")
        value_book = self.__dict__.get("_wb")
        if formula_book is not None and formula_book is not value_book:
            formula_book.close()
        if "_wb" in self.__dict__:
            value_book.close()

    def __enter__(self) -> Workbook:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"Workbook({self.path.name!r})"


def discover(paths: list[str], root: Path) -> list[Path]:
    """Expand glob patterns into a sorted, de-duplicated list of workbooks."""
    found: list[Path] = []
    for pattern in paths:
        found.extend(sorted(root.glob(pattern)))
    seen: dict[Path, None] = {}
    for p in found:
        if p.suffix.lower() in {".xlsx", ".xlsm"} and not p.name.startswith("~$"):
            seen.setdefault(p.resolve())
    return list(seen)
