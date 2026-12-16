"""Persist a TableSet between stages.

This is what makes the three stages runnable independently: each writes its
output to disk as parquet + a JSON sidecar, and each can start from disk
instead of from the previous stage's objects in memory.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from .contracts import Provenance, Table, TableSet

MANIFEST = "manifest.json"


def save(tables: TableSet, directory: str | Path) -> Path:
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, dict] = {}
    for name, table in tables.items():
        table.df.to_parquet(directory / f"{name}.parquet", index=False)
        manifest[name] = {
            "file": f"{name}.parquet",
            "shape": list(table.df.shape),
            "columns": list(map(str, table.df.columns)),
            "units": table.units,
            "labels": table.labels,
            "meta": _jsonable(table.meta),
            "provenance": {
                **{k: v for k, v in vars(table.provenance).items() if k != "produced_at"},
                "produced_at": table.provenance.produced_at.isoformat(),
                "parents": list(table.provenance.parents),
                "notes": _jsonable(table.provenance.notes),
            },
        }
    (directory / MANIFEST).write_text(json.dumps(manifest, indent=2, default=str))
    return directory / MANIFEST


def load(directory: str | Path) -> TableSet:
    directory = Path(directory)
    manifest = json.loads((directory / MANIFEST).read_text())
    out = TableSet()
    for name, entry in manifest.items():
        prov = dict(entry["provenance"])
        prov["produced_at"] = datetime.fromisoformat(prov["produced_at"])
        prov["parents"] = tuple(prov.get("parents", ()))
        out.add(
            Table(
                name=name,
                df=pd.read_parquet(directory / entry["file"]),
                provenance=Provenance(**prov),
                units=entry.get("units", {}),
                labels=entry.get("labels", {}),
                meta=entry.get("meta", {}),
            )
        )
    return out


def _jsonable(obj):
    try:
        json.dumps(obj)
        return obj
    except TypeError:
        return json.loads(json.dumps(obj, default=str))
