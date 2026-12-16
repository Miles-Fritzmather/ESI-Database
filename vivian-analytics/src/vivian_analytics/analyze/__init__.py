"""Stage 2 — DataFrames in, DataFrames (with derived columns) out.

Public surface:
    run(tables, config) -> TableSet

Depends on: pandas, contracts. Does NOT import scrape or plot.
"""

from __future__ import annotations

import logging

from ..config import AnalyzeConfig
from ..contracts import TableSet
from . import steps as _steps  # noqa: F401  (populates the registry)
from .base import Analysis, register, registry

log = logging.getLogger(__name__)

__all__ = ["run", "Analysis", "register", "registry"]


def run(tables: TableSet, config: AnalyzeConfig) -> TableSet:
    """Run the configured analysis steps in order, threading the TableSet through.

    Steps run in the order listed in config (or registration order if unlisted).
    A step whose `requires` are unmet is skipped with a warning, so a partial
    scrape still yields whatever analysis is possible.
    """
    out = TableSet(dict(tables))
    order = config.steps or registry.names()

    for name in order:
        cls = registry.get(name)
        step = cls(params=config.params, **(config.options.get(name) or {}))
        if not step.can_run(out):
            missing = [r for r in step.requires if r not in out]
            log.warning("skipping %s - missing input table(s) %s", name, missing)
            continue
        produced = step.apply(out)
        for table in produced:
            out.add(table, overwrite=True)
        log.info("%s -> %s", name, [t.name for t in produced] or "(in place)")

    return out
