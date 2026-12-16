"""Site consolidation by geographic proximity."""

from __future__ import annotations

import pandas as pd

from consolidate_sites import consolidate_sites_canonical, haversine_feet
from dedupe_canonical import dedupe_canonical_dataframe
from sql_injector import REQUIRED_COLUMNS


def _row(**kwargs):
    base = {c: None for c in REQUIRED_COLUMNS}
    base.update(kwargs)
    return base


def test_haversine_feet_short_distance():
    # ~6 feet apart in longitude at 30°N
    d = haversine_feet(30.0, -97.0, 30.0, -97.00002)
    assert 0 < d < 10


def test_consolidate_merges_nearby_distinct_names():
    rows = [
        _row(
            site_name="Site A",
            latitude=30.0,
            longitude=-97.0,
            sample_key="x|a|2020-01-01|1",
            lab_name="L",
            analyte="ca_mgl",
            value=1.0,
            unit="mg/L",
        ),
        _row(
            site_name="Site B",
            latitude=30.0,
            longitude=-97.00002,
            sample_key="x|b|2020-01-01|2",
            lab_name="L",
            analyte="ca_mgl",
            value=2.0,
            unit="mg/L",
        ),
    ]
    out, stats = consolidate_sites_canonical(pd.DataFrame(rows), radius_feet=10.0)
    assert stats["sites_collapsed"] == 1
    assert out["site_name"].nunique() == 1
    assert out["latitude"].nunique() == 1


def test_consolidate_then_dedupe_can_merge_visits():
    """After collapsing coordinates, same-day identical lab panels dedupe."""
    rows = [
        _row(
            site_name="Alpha",
            latitude=30.0,
            longitude=-97.0,
            sample_datetime="2020-06-01T09:00:00",
            sample_key="src1|Alpha|2020-06-01|1",
            ph=7.0,
            lab_name="Lab",
            analyte="ca_mgl",
            value=5.0,
            unit="mg/L",
        ),
        _row(
            site_name="Beta",
            latitude=30.0,
            longitude=-97.00002,
            sample_datetime="2020-06-01T15:00:00",
            sample_key="src2|Beta|2020-06-01|2",
            ph=7.0,
            lab_name="Lab",
            analyte="ca_mgl",
            value=5.0,
            unit="mg/L",
        ),
    ]
    df = pd.DataFrame(rows)
    consolidated, _ = consolidate_sites_canonical(df, radius_feet=10.0)
    out, stats = dedupe_canonical_dataframe(consolidated)
    assert stats["samples_removed"] == 1
    assert out["sample_key"].nunique() == 1


def test_consolidate_does_not_merge_far_apart():
    rows = [
        _row(site_name="A", latitude=30.0, longitude=-97.0, sample_key="a|1"),
        _row(site_name="B", latitude=30.01, longitude=-97.0, sample_key="b|2"),
    ]
    out, stats = consolidate_sites_canonical(pd.DataFrame(rows), radius_feet=10.0)
    assert stats["sites_collapsed"] == 0
    assert out["site_name"].nunique() == 2
