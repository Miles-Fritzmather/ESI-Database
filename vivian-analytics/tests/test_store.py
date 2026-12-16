from __future__ import annotations

from pathlib import Path

from vivian_analytics import store
from vivian_analytics.contracts import TableSet


def test_roundtrip_preserves_metadata(sample_tables: TableSet, tmp_path: Path):
    store.save(sample_tables, tmp_path)
    loaded = store.load(tmp_path)

    original = sample_tables["example_sheet__q3_summary"]
    restored = loaded["example_sheet__q3_summary"]

    assert restored.df.equals(original.df)
    assert restored.units == original.units
    assert restored.provenance.source == original.provenance.source
