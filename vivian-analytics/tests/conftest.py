from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from make_sample_workbook import build  # noqa: E402

from vivian_analytics.contracts import Provenance, Table, TableSet  # noqa: E402


@pytest.fixture
def sample_workbook(tmp_path: Path) -> Path:
    return build(tmp_path / "sample_q3.xlsx")


@pytest.fixture
def sample_tables() -> TableSet:
    """A hand-built TableSet, so `analyze` is testable without any Excel."""
    df = pd.DataFrame(
        {
            "region": ["A", "A", "A", "B", "B", "B"],
            "period": pd.to_datetime(["2026-01-01", "2026-02-01", "2026-03-01"] * 2),
            "value": [100.0, 110.0, 121.0, 200.0, 180.0, 189.0],
        }
    )
    table = Table(
        name="example_sheet__q3_summary",
        df=df,
        provenance=Provenance(source="fixture", producer="test"),
        units={"value": "units"},
    )
    return TableSet([table])
