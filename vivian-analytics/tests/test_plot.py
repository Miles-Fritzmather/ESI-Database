from __future__ import annotations

from pathlib import Path

from vivian_analytics import analyze, plot
from vivian_analytics.config import AnalyzeConfig, PlotConfig
from vivian_analytics.contracts import TableSet


def test_every_runnable_chart_renders(sample_tables: TableSet, tmp_path: Path):
    tables = analyze.run(sample_tables, AnalyzeConfig())
    written = plot.run(tables, PlotConfig(dpi=72), tmp_path)

    runnable = {
        name
        for name in plot.registry.names()
        if all(req in tables for req in plot.registry.get(name).requires)
    }
    assert {p.stem for p in written} == runnable
    assert runnable
    assert all(p.exists() and p.stat().st_size > 0 for p in written)


def test_dark_theme_renders(sample_tables: TableSet, tmp_path: Path):
    tables = analyze.run(sample_tables, AnalyzeConfig())
    written = plot.run(tables, PlotConfig(dpi=72, theme="dark", charts=["region_totals"]), tmp_path)
    assert len(written) == 1


def test_chart_with_missing_table_is_skipped(tmp_path: Path):
    assert plot.run(TableSet(), PlotConfig(dpi=72), tmp_path) == []


def test_series_slots_are_not_cycled():
    import pytest

    from vivian_analytics.plot.theme import LIGHT

    with pytest.raises(ValueError):
        LIGHT.series_color(len(LIGHT.categorical))
