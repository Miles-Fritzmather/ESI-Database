"""Tests for canonical dataframe deduplication."""

from __future__ import annotations

import pandas as pd

from dedupe_canonical import dedupe_canonical_dataframe
from sql_injector import REQUIRED_COLUMNS


def _row(**kwargs):
    base = {c: None for c in REQUIRED_COLUMNS}
    base.update(kwargs)
    return base


def test_dedupe_removes_same_spot_day_and_lab_panel():
    rows = [
        _row(
            site_name="DSP40",
            latitude=30.1,
            longitude=-97.7,
            watershed="Waller",
            sample_datetime="2020-06-15T10:00:00",
            sample_key="master|DSP40|2020-06-15|a",
            lab_name="Lab A",
            analyte="ca_mgl",
            value=50.0,
            unit="mg/L",
        ),
        _row(
            site_name="DSP40",
            latitude=30.1,
            longitude=-97.7,
            watershed="Waller",
            sample_datetime="2020-06-15T14:00:00",
            sample_key="banner|DSP40|2020-06-15|b",
            lab_name="Lab A",
            analyte="ca_mgl",
            value=50.0,
            unit="mg/L",
        ),
        _row(
            site_name="DSP40",
            latitude=30.1,
            longitude=-97.7,
            watershed="Waller",
            sample_datetime="2020-06-16T10:00:00",
            sample_key="master|DSP40|2020-06-16|c",
            lab_name="Lab A",
            analyte="ca_mgl",
            value=50.0,
            unit="mg/L",
        ),
    ]
    df = pd.DataFrame(rows)
    out, stats = dedupe_canonical_dataframe(df)
    assert stats["samples_removed"] == 1
    assert out["sample_key"].nunique() == 2
    assert "banner|DSP40|2020-06-15|b" not in set(out["sample_key"])


def test_dedupe_keeps_same_day_different_field_measurements():
    rows = [
        _row(
            site_name="Site X",
            latitude=30.0,
            longitude=-97.0,
            sample_datetime="2021-01-01T00:00:00",
            sample_key="a|1",
            ph=7.0,
            lab_name="Lab",
            analyte="ca_mgl",
            value=10.0,
            unit="mg/L",
        ),
        _row(
            site_name="Site X",
            latitude=30.0,
            longitude=-97.0,
            sample_datetime="2021-01-01T12:00:00",
            sample_key="b|2",
            ph=8.0,
            lab_name="Lab",
            analyte="ca_mgl",
            value=10.0,
            unit="mg/L",
        ),
    ]
    out, stats = dedupe_canonical_dataframe(pd.DataFrame(rows))
    assert stats["samples_removed"] == 0
    assert out["sample_key"].nunique() == 2


def test_dedupe_keeps_same_day_different_lab_results():
    rows = [
        _row(
            site_name="Site X",
            latitude=30.0,
            longitude=-97.0,
            sample_datetime="2021-01-01T00:00:00",
            sample_key="a|1",
            lab_name="Lab",
            analyte="ca_mgl",
            value=10.0,
            unit="mg/L",
        ),
        _row(
            site_name="Site X",
            latitude=30.0,
            longitude=-97.0,
            sample_datetime="2021-01-01T12:00:00",
            sample_key="b|2",
            lab_name="Lab",
            analyte="ca_mgl",
            value=20.0,
            unit="mg/L",
        ),
    ]
    out, stats = dedupe_canonical_dataframe(pd.DataFrame(rows))
    assert stats["samples_removed"] == 0
    assert out["sample_key"].nunique() == 2
