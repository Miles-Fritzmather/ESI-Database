"""The only module that knows about all three stages.

Each stage is importable and runnable on its own; this just wires them
together and persists the hand-offs so any stage can be re-run in isolation.
"""

from __future__ import annotations

import logging
from pathlib import Path

from . import analyze, plot, scrape, store
from .config import Config
from .contracts import TableSet

log = logging.getLogger(__name__)


def run_scrape(config: Config, *, persist: bool = True) -> TableSet:
    tables = scrape.run(config.scrape, root=config.paths.root)
    if persist:
        store.save(tables, config.paths.interim)
        log.info("wrote %d scraped table(s) -> %s", len(tables), config.paths.interim)
    return tables


def run_analyze(config: Config, tables: TableSet | None = None, *, persist: bool = True) -> TableSet:
    tables = tables if tables is not None else store.load(config.paths.interim)
    result = analyze.run(tables, config.analyze)
    if persist:
        store.save(result, config.paths.processed)
        log.info("wrote %d analyzed table(s) -> %s", len(result), config.paths.processed)
    return result


def run_plot(config: Config, tables: TableSet | None = None) -> list[Path]:
    tables = tables if tables is not None else store.load(config.paths.processed)
    figures = plot.run(tables, config.plot, config.paths.figures)
    log.info("wrote %d figure(s) -> %s", len(figures), config.paths.figures)
    return figures


def run_all(config: Config) -> list[Path]:
    scraped = run_scrape(config)
    analyzed = run_analyze(config, scraped)
    return run_plot(config, analyzed)
