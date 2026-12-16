"""Chart contract + registry.

A chart reads named tables and returns a matplotlib Figure. It performs **no
calculation** — if a chart needs a number that isn't a column, that number
belongs in an analysis step. This keeps the two stages swappable: any chart can
be re-pointed at a different table, and any analysis can be re-plotted.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any

import matplotlib.pyplot as plt

from .._registry import Registry
from ..contracts import TableSet
from .theme import Theme

log = logging.getLogger(__name__)


class Chart(ABC):
    """Base class for all charts."""

    name: str = ""
    #: Table names this chart needs; the runner skips the chart if any is absent.
    requires: tuple[str, ...] = ()
    title: str = ""
    subtitle: str = ""
    figsize: tuple[float, float] = (8.0, 4.5)

    def __init__(self, theme: Theme, **options: Any) -> None:
        self.theme = theme
        self.options = options

    @abstractmethod
    def draw(self, tables: TableSet, ax: plt.Axes) -> None:
        """Draw onto `ax`. The runner owns figure creation and saving."""

    # -- runner hooks ----------------------------------------------------
    def can_run(self, tables: TableSet) -> bool:
        return all(name in tables for name in self.requires)

    def build(self, tables: TableSet) -> plt.Figure:
        fig, ax = plt.subplots(figsize=self.options.get("figsize", self.figsize))
        self.draw(tables, ax)
        from .theme import titles

        titles(
            ax,
            self.options.get("title", self.title),
            self.options.get("subtitle", self.subtitle),
            self.theme,
        )
        return fig


registry: Registry[type[Chart]] = Registry("chart")


def register(name: str):
    def decorate(cls: type[Chart]) -> type[Chart]:
        cls.name = name
        return registry.register(name)(cls)

    return decorate
