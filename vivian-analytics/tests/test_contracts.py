from __future__ import annotations

import pandas as pd
import pytest

from vivian_analytics.contracts import Provenance, Table, TableSet


def make_table(name="t") -> Table:
    return Table(name=name, df=pd.DataFrame({"a": [1, 2]}), provenance=Provenance(source="x"))


def test_tableset_rejects_duplicate_names():
    ts = TableSet([make_table()])
    with pytest.raises(KeyError):
        ts.add(make_table())
    ts.add(make_table(), overwrite=True)
    assert len(ts) == 1


def test_derive_records_lineage():
    parent = make_table("parent")
    child = parent.derive("child", parent.df.assign(b=3), producer="step_one")
    assert child.provenance.parents == ("parent",)
    assert child.provenance.producer == "step_one"


def test_label_includes_units():
    t = make_table()
    t.units["a"] = "kg"
    t.labels["a"] = "Mass"
    assert t.label("a") == "Mass (kg)"
    assert t.label("missing") == "missing"
