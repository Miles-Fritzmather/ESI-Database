"""Stage 1 — Excel in, tidy DataFrames out.

Public surface:
    run(paths, config) -> TableSet

Depends on: openpyxl, pandas, contracts. Does NOT import analyze or plot.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from ..config import ScrapeConfig
from ..contracts import PipelineError, Provenance, Table, TableSet
from . import clean, locate  # noqa: F401  (re-exported for extractor authors)
from . import extractors as _extractors  # noqa: F401  (populates the registry)
from .base import Extractor, register, registry
from .workbook import Workbook, discover

log = logging.getLogger(__name__)

__all__ = ["run", "run_one", "Extractor", "register", "registry", "Workbook", "clean", "locate"]


def run(config: ScrapeConfig, *, root: Path, inputs: list[Path] | None = None) -> TableSet:
    """Scrape every configured workbook and merge the results."""
    files = inputs if inputs is not None else discover(config.inputs, root)
    if not files:
        raise PipelineError(f"no workbooks matched {config.inputs} under {root}")

    out = TableSet()
    for path in files:
        for table in run_one(path, config):
            if table.name not in out:
                out.add(table)
                continue
            existing = out[table.name]
            if _same_shape(existing, table):
                out.add(_concat(existing, table), overwrite=True)
                continue
            out.add(_rename(table, f"{table.name}__{path.stem}"))
    log.info("scraped %d table(s) from %d workbook(s)", len(out), len(files))
    return out


def run_one(path: Path, config: ScrapeConfig) -> list:
    """Scrape a single workbook with every applicable extractor."""
    names = config.extractors or registry.names()
    tables = []
    with Workbook(path) as wb:
        for name in names:
            cls = registry.get(name)
            extractor = cls(**(config.options.get(name) or {}))
            try:
                if not extractor.applies_to(wb):
                    log.debug("%s: %s does not apply", path.name, name)
                    continue
                found = extractor.extract(wb)
            except Exception as exc:  # noqa: BLE001 — one bad sheet shouldn't kill the run
                if config.strict:
                    raise PipelineError(f"{name} failed on {path.name}: {exc}") from exc
                log.error("%s: extractor %s failed: %s", path.name, name, exc)
                continue
            log.info("%s: %s -> %d table(s)", path.name, name, len(found))
            tables.extend(found)
    return tables


def _rename(table, name: str):
    return replace(table, name=name)


def _same_shape(left: Table, right: Table) -> bool:
    return (
        list(left.df.columns) == list(right.df.columns)
        and left.units == right.units
        and left.labels == right.labels
    )


def _concat(left: Table, right: Table) -> Table:
    """Combine the same extractor/table shape across workbooks.

    The source workbook is already an explicit column on emitted tables, so a
    union remains traceable while downstream analysis gets one stable name.
    """
    sources = _sources(left) + _sources(right)
    unique_sources = list(dict.fromkeys(sources))
    notes = {**left.provenance.notes, "sources": unique_sources}
    return replace(
        left,
        df=pd.concat([left.df, right.df], ignore_index=True),
        provenance=Provenance(
            source="multiple workbooks",
            producer=left.provenance.producer,
            produced_at=datetime.now(UTC),
            notes=notes,
        ),
        meta={**left.meta, "source_count": len(unique_sources)},
    )


def _sources(table: Table) -> list[str]:
    noted = table.provenance.notes.get("sources")
    return list(noted) if noted else [table.provenance.source]
