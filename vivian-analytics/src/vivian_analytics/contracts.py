"""Shared data contracts.

This is the ONLY module that all three stages are allowed to import from each
other's direction. `scrape` produces `Table`s, `analyze` consumes and produces
`Table`s, `plot` consumes `Table`s. No stage imports another stage.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any

import pandas as pd


@dataclass(frozen=True)
class Provenance:
    """Where a table came from, so a number can always be traced to a cell."""

    source: str                      # workbook path (or "analyze:<step>")
    sheet: str | None = None
    cell_range: str | None = None    # e.g. "B7:M42"
    producer: str = ""               # extractor / analysis step name
    produced_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    parents: tuple[str, ...] = ()    # names of upstream tables
    notes: dict[str, Any] = field(default_factory=dict)


@dataclass
class Table:
    """A tidy DataFrame plus the metadata the later stages need.

    `df` is expected to be *tidy*: one observation per row, one variable per
    column, no merged-header residue, no spacer rows. Getting there is the
    scraper's whole job.
    """

    name: str
    df: pd.DataFrame
    provenance: Provenance
    units: dict[str, str] = field(default_factory=dict)   # column -> unit label
    labels: dict[str, str] = field(default_factory=dict)  # column -> display name
    meta: dict[str, Any] = field(default_factory=dict)

    def label(self, column: str) -> str:
        """Display name for a column, falling back to the raw column name."""
        base = self.labels.get(column, column)
        unit = self.units.get(column)
        return f"{base} ({unit})" if unit else base

    def derive(self, name: str, df: pd.DataFrame, producer: str, **meta: Any) -> Table:
        """Make a child table that keeps this one's metadata and lineage."""
        return Table(
            name=name,
            df=df,
            provenance=Provenance(
                source=f"analyze:{producer}",
                producer=producer,
                parents=(self.name,),
                notes=meta,
            ),
            units=dict(self.units),
            labels=dict(self.labels),
            meta={**self.meta, **meta},
        )

    def with_df(self, df: pd.DataFrame) -> Table:
        return replace(self, df=df)


class TableSet(Mapping[str, Table]):
    """An ordered, name-keyed bag of tables — the currency between stages."""

    def __init__(self, tables: Mapping[str, Table] | list[Table] | None = None) -> None:
        self._tables: dict[str, Table] = {}
        if isinstance(tables, Mapping):
            self._tables.update(tables)
        elif tables:
            for t in tables:
                self.add(t)

    # -- Mapping protocol ------------------------------------------------
    def __getitem__(self, key: str) -> Table:
        return self._tables[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._tables)

    def __len__(self) -> int:
        return len(self._tables)

    # -- mutation --------------------------------------------------------
    def add(self, table: Table, *, overwrite: bool = False) -> TableSet:
        if table.name in self._tables and not overwrite:
            raise KeyError(f"table {table.name!r} already exists")
        self._tables[table.name] = table
        return self

    def extend(self, tables: TableSet | list[Table], *, overwrite: bool = False) -> TableSet:
        items = tables.values() if isinstance(tables, TableSet) else tables
        for t in items:
            self.add(t, overwrite=overwrite)
        return self

    def select(self, *names: str) -> TableSet:
        return TableSet([self._tables[n] for n in names])

    def __repr__(self) -> str:
        rows = ", ".join(f"{n}{tuple(t.df.shape)}" for n, t in self._tables.items())
        return f"TableSet({rows})"


class PipelineError(RuntimeError):
    """Raised when a stage cannot honour its contract."""
