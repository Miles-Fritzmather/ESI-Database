"""Generic, bounded structure scraper for unfamiliar workbooks."""

from __future__ import annotations

from ...contracts import Table
from ..base import Extractor, register
from ..profile import profile_workbook
from ..workbook import Workbook


@register("structure_profile")
class StructureProfileExtractor(Extractor):
    """Emit workbook, sheet, header, and row-block inventories.

    This extractor deliberately does not assign scientific meaning.  It is the
    first pass used to group workbook shapes and choose the semantic extractors
    that should follow.
    """

    def extract(self, wb: Workbook) -> list[Table]:
        frames = profile_workbook(
            wb,
            max_rows=int(self.options.get("max_rows", 5_000)),
            max_columns=int(self.options.get("max_columns", 500)),
            max_header_candidates=int(self.options.get("max_header_candidates", 20)),
        )
        return [
            self.emit(
                frame,
                wb=wb,
                sheet="*",
                name=name,
                profile_kind=name,
                scan_limits={
                    "max_rows": int(self.options.get("max_rows", 5_000)),
                    "max_columns": int(self.options.get("max_columns", 500)),
                },
            )
            for name, frame in frames.items()
        ]
