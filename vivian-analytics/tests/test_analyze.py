from __future__ import annotations

import pytest

from vivian_analytics import analyze
from vivian_analytics.config import AnalyzeConfig
from vivian_analytics.contracts import TableSet

STEPS = ["period_growth", "share_of_total", "region_summary", "period_totals"]


@pytest.fixture
def analyzed(sample_tables: TableSet) -> TableSet:
    return analyze.run(sample_tables, AnalyzeConfig(steps=STEPS))


def test_growth_columns(analyzed: TableSet):
    df = analyzed["example_sheet__q3_summary"].df
    a = df[df["region"] == "A"].sort_values("period")
    assert a["delta"].iloc[0] != a["delta"].iloc[0] or a["delta"].isna().iloc[0]  # first is NaN
    assert a["pct_change"].iloc[1] == pytest.approx(0.10)
    assert a["indexed"].iloc[2] == pytest.approx(121.0)


def test_shares_sum_to_one_per_period(analyzed: TableSet):
    df = analyzed["example_sheet__q3_summary"].df
    assert df.groupby("period")["share"].sum().round(9).eq(1.0).all()


def test_region_summary_grain_and_math(analyzed: TableSet):
    df = analyzed["region_summary"].df
    assert len(df) == 2
    a = df.set_index("region").loc["A"]
    assert a["total"] == pytest.approx(331.0)
    assert a["overall_growth"] == pytest.approx(0.21)


def test_period_totals_rolling(analyzed: TableSet):
    df = analyzed["period_totals"].df
    assert list(df["total"]) == pytest.approx([300.0, 290.0, 310.0])
    assert df["rolling_3"].iloc[0] == pytest.approx(300.0)


def test_missing_input_is_skipped_not_fatal():
    out = analyze.run(TableSet(), AnalyzeConfig(steps=STEPS))
    assert len(out) == 0


def test_lineage_is_recorded(analyzed: TableSet):
    assert analyzed["region_summary"].provenance.parents == ("example_sheet__q3_summary",)
