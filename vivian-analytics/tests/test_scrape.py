from __future__ import annotations

from pathlib import Path

import pandas as pd

from vivian_analytics import scrape
from vivian_analytics.config import ScrapeConfig
from vivian_analytics.scrape import clean, locate
from vivian_analytics.scrape.workbook import Workbook


def test_filled_grid_broadcasts_merged_cells(sample_workbook: Path):
    with Workbook(sample_workbook) as wb:
        grid = wb.filled_grid("Q3 Summary")
    assert grid.iat[0, 0] == "Q3 2026 Regional Summary"
    assert grid.iat[0, 4] == "Q3 2026 Regional Summary"  # merged across A1:E1


def test_locate_finds_anchor_and_block(sample_workbook: Path):
    with Workbook(sample_workbook) as wb:
        grid = wb.filled_grid("Q3 Summary")
    anchor = locate.find(grid, r"^\s*Region\s*$")
    block = locate.block_below(grid, anchor)
    frame = block.to_frame(header_rows=1)
    assert list(frame.columns)[:4] == ["Region", "Jan", "Feb", "Mar"]
    assert len(frame) == 4  # stops at the blank row before "Total"


def test_extractor_produces_tidy_long_table(sample_workbook: Path):
    tables = scrape.run(ScrapeConfig(inputs=["*.xlsx"], strict=True), root=sample_workbook.parent)
    assert "example_sheet__q3_summary" in tables

    df = tables["example_sheet__q3_summary"].df
    assert set(df.columns) >= {"region", "period", "value"}
    assert pd.api.types.is_numeric_dtype(df["value"])
    assert pd.api.types.is_datetime64_any_dtype(df["period"])
    assert len(df) == 12                       # 4 regions x 3 months
    assert "Total" not in set(df["region"])    # inherited totals dropped
    assert set(df["region"]) == {"Northeast", "Southwest", "Midwest", "Pacific"}


def test_provenance_points_back_at_the_sheet(sample_workbook: Path):
    tables = scrape.run(ScrapeConfig(inputs=["*.xlsx"], strict=True), root=sample_workbook.parent)
    prov = tables["example_sheet__q3_summary"].provenance
    assert prov.sheet == "Q3 Summary"
    assert prov.cell_range and ":" in prov.cell_range


def test_to_numeric_handles_excel_flavours():
    s = pd.Series(["1,234", "(56)", "$3.4", "12%", "n/a", "-", "BLOD", "blod"])
    out = clean.to_numeric(s)
    assert list(out[:4]) == [1234.0, -56.0, 3.4, 12.0]
    assert out[4:].isna().all()


def test_structure_profile_finds_sheet_shape_and_header(sample_workbook: Path):
    tables = scrape.run(
        ScrapeConfig(inputs=["*.xlsx"], extractors=["structure_profile"], strict=True),
        root=sample_workbook.parent,
    )

    assert set(tables) == {
        "workbook_profile",
        "sheet_profile",
        "header_profile",
        "row_block_profile",
    }
    sheets = tables["sheet_profile"].df.set_index("sheet")
    assert sheets.loc["Q3 Summary", "content_range_scanned"] == "A1:E9"
    assert sheets.loc["Q3 Summary", "primary_header_row"] == 3
    assert sheets.loc["Notes", "shape"] == "sparse_or_unclassified"


def test_structure_profiles_concatenate_across_workbooks(sample_workbook: Path, tmp_path: Path):
    second = tmp_path / "sample_copy.xlsx"
    second.write_bytes(sample_workbook.read_bytes())

    tables = scrape.run(
        ScrapeConfig(inputs=["*.xlsx"], extractors=["structure_profile"], strict=True),
        root=tmp_path,
    )

    workbooks = tables["workbook_profile"].df
    assert len(workbooks) == 2
    assert set(workbooks["source_file"]) == {sample_workbook.name, second.name}
    assert tables["workbook_profile"].provenance.source == "multiple workbooks"
