"""Analysis contract + registry.

An analysis step is a **pure function of a TableSet**: it reads named tables,
computes columns or aggregates, and returns new/updated tables. It never reads
Excel and never draws anything. That is what lets the whole analyze stage run
against fixture DataFrames in a unit test.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

import pandas as pd

from .._registry import Registry
from ..contracts import Table, TableSet

log = logging.getLogger(__name__)


class Analysis(ABC):
    """Base class for all analysis steps."""

    name: str = ""
    #: Table names this step needs; the runner skips the step if any is absent.
    requires: tuple[str, ...] = ()
    #: Table names this step produces (documentation + dependency ordering).
    produces: tuple[str, ...] = ()

    def __init__(self, params: dict[str, Any] | None = None, **options: Any) -> None:
        self.params = params or {}
        self.options = options

    @abstractmethod
    def apply(self, tables: TableSet) -> list[Table]:
        """Return the tables this step adds or replaces."""

    # -- helpers ---------------------------------------------------------
    def can_run(self, tables: TableSet) -> bool:
        return all(name in tables for name in self.requires)

    def derive(self, parent: Table, df: pd.DataFrame, name: str, **meta: Any) -> Table:
        return parent.derive(name=name, df=df, producer=self.name, **meta)


registry: Registry[type[Analysis]] = Registry("analysis")


def register(name: str):
    def decorate(cls: type[Analysis]) -> type[Analysis]:
        cls.name = name
        return registry.register(name)(cls)

    return decorate
