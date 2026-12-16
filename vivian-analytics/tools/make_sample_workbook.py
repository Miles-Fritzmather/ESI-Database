"""Generate a sample workbook matching the template extractor's layout.

    python tools/make_sample_workbook.py data/raw/sample_q3.xlsx

Useful for exercising the pipeline before the real workbooks arrive, and for
building test fixtures.
"""

from __future__ import annotations

import sys
from pathlib import Path

from openpyxl import Workbook

ROWS = [
    ["Northeast", 1204, 1310, 1288, "*"],
    ["Southwest", 940, 905, 961, None],
    ["Midwest", 1502, 1477, 1610, None],
    ["Pacific", 812, 878, 843, "(1)"],
]


def build(path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "Q3 Summary"

    ws["A1"] = "Q3 2026 Regional Summary"
    ws.merge_cells("A1:E1")                       # merged title, as real sheets do
    # row 2 intentionally blank
    ws.append([])
    ws.append(["Region", "Jan", "Feb", "Mar", "Notes"])
    for row in ROWS:
        ws.append(row)
    ws.append([])
    ws.append(["Total", 4458, 4570, 4702, None])  # inherited total; scrape drops it

    ws2 = wb.create_sheet("Notes")
    ws2["A1"] = "Figures are provisional."

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "data/raw/sample_q3.xlsx")
    print(build(out))
