"""Stage 3 — analyzed DataFrames in, figures out.

Public surface:
    run(tables, config, outdir) -> list[Path]

Depends on: matplotlib, pandas, contracts. Does NOT import scrape or analyze.
"""

from __future__ import annotations

import logging
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless by default; a notebook can override before import

import matplotlib.pyplot as plt  # noqa: E402

from ..config import PlotConfig  # noqa: E402
from ..contracts import TableSet  # noqa: E402
from . import charts as _charts  # noqa: E402,F401  (populates the registry)
from . import marks, theme  # noqa: E402,F401
from .base import Chart, register, registry  # noqa: E402

log = logging.getLogger(__name__)

__all__ = ["run", "Chart", "register", "registry", "marks", "theme"]


def run(tables: TableSet, config: PlotConfig, outdir: str | Path) -> list[Path]:
    """Render the configured charts and write them to `outdir`."""
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    active = theme.get(config.theme)
    theme.apply(active, dpi=config.dpi)

    written: list[Path] = []
    for name in config.charts or registry.names():
        cls = registry.get(name)
        chart = cls(active, **(config.options.get(name) or {}))
        if not chart.can_run(tables):
            missing = [r for r in chart.requires if r not in tables]
            log.warning("skipping chart %s - missing table(s) %s", name, missing)
            continue
        fig = chart.build(tables)
        for fmt in config.formats:
            path = outdir / f"{name}.{fmt}"
            fig.savefig(path, format=fmt)
            written.append(path)
        plt.close(fig)
        log.info("chart %s -> %s", name, ", ".join(p.name for p in written[-len(config.formats):]))

    return written
