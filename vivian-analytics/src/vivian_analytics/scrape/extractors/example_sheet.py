"""TEMPLATE extractor — copy this file to add a new workbook shape.

The pattern to follow:
  1. `applies_to`  — cheap sheet-name / anchor-cell check.
  2. locate        — anchor on visible text, never on hardcoded cell addresses.
  3. clean         — coerce types, drop spacers and inherited totals.
  4. reshape       — melt wide year/month columns into tidy long form.
  5. `emit`        — attach units, labels, and provenance.

Assumed sheet layout (replace with the real one):

        A            B         C        D        E
    1   Q3 2026 Regional Summary
    2
    3   Region       Jan       Feb      Mar      Notes
    4   Northeast    1,204     1,310    1,288    *
    5   Southwest      940       905      961
    6   (blank)
    7   Total        2,144     2,215    2,249
"""

from __future__ import annotations

import pandas as pd

from ...contracts import Table
from .. import clean, locate
from ..base import Extractor, register
from ..workbook import Workbook


def _slug(text: str) -> str:
    return clean.normalize_columns(pd.DataFrame(columns=[text])).columns[0]


@register("example_sheet")
class ExampleSheetExtractor(Extractor):
    sheet_pattern = r"summary|regional"
    required_columns = ("region", "period", "value")

    #: Text that marks the top-left of the block we want.
    anchor = r"^\s*Region\s*$"

    def applies_to(self, wb: Workbook) -> bool:
        for sheet in wb.match_sheets(self.sheet_pattern):
            if locate.find(wb.filled_grid(sheet), self.anchor, required=False):
                return True
        return False

    def extract(self, wb: Workbook) -> list[Table]:
        tables: list[Table] = []
        for sheet in wb.match_sheets(self.sheet_pattern):
            grid = wb.filled_grid(sheet)
            anchor = locate.find(grid, self.anchor, required=False)
            if anchor is None:
                continue

            block = locate.block_below(grid, anchor, skip=0, stop_on_blank_rows=1)
            wide = clean.normalize_columns(block.to_frame(header_rows=1))
            wide = clean.drop_empty(wide)
            wide = clean.drop_total_rows(wide, "region")

            long = self._to_long(wide)

            tables.append(
                self.emit(
                    long,
                    wb=wb,
                    sheet=sheet,
                    name=f"example_sheet__{_slug(sheet)}",
                    cell_range=block.a1,
                    units={"value": "units"},
                    labels={"value": "Reported value", "period": "Month"},
                    source_sheet=sheet,
                )
            )
        return tables

    @staticmethod
    def _to_long(wide: pd.DataFrame) -> pd.DataFrame:
        """Melt the month columns into (region, period, value) rows."""
        id_cols = [c for c in ("region", "notes") if c in wide.columns]
        value_cols = [c for c in wide.columns if c not in id_cols]

        long = wide.melt(id_vars=id_cols, value_vars=value_cols, var_name="period", value_name="value")
        long["region"] = clean.strip_footnotes(long["region"])
        long["value"] = clean.to_numeric(long["value"])
        long["period"] = clean.to_datetime(long["period"] + " 2026", format="%b %Y")
        return long.dropna(subset=["value"]).reset_index(drop=True)
