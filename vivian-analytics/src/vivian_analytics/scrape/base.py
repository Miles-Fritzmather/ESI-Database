"""Extractor contract + registry.

An extractor owns exactly one recognisable *shape* of data in a workbook
(usually one sheet, sometimes one block within a sheet). It answers two
questions: "does this workbook contain my shape?" and "give me that shape as
tidy tables". Nothing else. All the workbook-specific ugliness lives here and
never leaks into `analyze` or `plot`.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from typing import Any

import pandas as pd

from .._registry import Registry
from ..contracts import Provenance, Table
from .workbook import Workbook

log = logging.getLogger(__name__)


class Extractor(ABC):
    """Base class for all extractors."""

    name: str = ""
    #: Regex matched against sheet names to find candidate sheets.
    sheet_pattern: str = ".*"
    #: Columns every emitted table must have (checked before the table is returned).
    required_columns: tuple[str, ...] = ()

    def __init__(self, **options: Any) -> None:
        self.options = options

    # -- to implement ----------------------------------------------------
    def applies_to(self, wb: Workbook) -> bool:
        """Cheap check: is this extractor's data in this workbook at all?"""
        return bool(wb.match_sheets(self.sheet_pattern))

    @abstractmethod
    def extract(self, wb: Workbook) -> list[Table]:
        """Pull tidy tables out of `wb`. Use `self.emit()` to build them."""

    # -- helpers ---------------------------------------------------------
    def emit(
        self,
        df: pd.DataFrame,
        *,
        wb: Workbook,
        sheet: str,
        name: str | None = None,
        cell_range: str | None = None,
        units: dict[str, str] | None = None,
        labels: dict[str, str] | None = None,
        **meta: Any,
    ) -> Table:
        out = df.reset_index(drop=True)
        if "source_file" not in out.columns:
            out.insert(0, "source_file", wb.path.name)
        table = Table(
            name=name or self.name,
            df=out,
            provenance=Provenance(
                source=str(wb.path),
                sheet=sheet,
                cell_range=cell_range,
                producer=self.name,
                produced_at=datetime.now(UTC),
                notes=meta,
            ),
            units=units or {},
            labels=labels or {},
            meta=meta,
        )
        self.validate(table)
        return table

    def validate(self, table: Table) -> None:
        missing = [c for c in self.required_columns if c not in table.df.columns]
        if missing:
            raise ValueError(
                f"{self.name}: table {table.name!r} missing required columns {missing}; "
                f"got {list(table.df.columns)}"
            )
        if table.df.empty:
            log.warning("%s produced an empty table %r", self.name, table.name)


registry: Registry[type[Extractor]] = Registry("extractor")


def register(name: str):
    """Decorator: register an Extractor subclass under `name`."""

    def decorate(cls: type[Extractor]) -> type[Extractor]:
        cls.name = name
        return registry.register(name)(cls)

    return decorate
