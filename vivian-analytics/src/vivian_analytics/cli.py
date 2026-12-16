"""Command line entry point.

    vivian scrape   [-c config.yaml]      # xlsx  -> data/interim
    vivian analyze  [-c config.yaml]      # interim -> data/processed
    vivian plot     [-c config.yaml]      # processed -> data/figures
    vivian run      [-c config.yaml]      # all three, in memory
    vivian list                           # what is registered in each stage

Each stage reads its input from disk, so `vivian plot` after tweaking a chart
never re-parses a workbook.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import pipeline
from .config import Config
from .logging_setup import setup


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vivian", description=__doc__)
    parser.add_argument("-c", "--config", type=Path, default=Path("config/default.yaml"))
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    for name, help_ in [
        ("scrape", "read workbooks -> tidy tables"),
        ("analyze", "tidy tables -> derived columns and summaries"),
        ("plot", "analyzed tables -> figures"),
        ("run", "all three stages end to end"),
        ("list", "show registered extractors, analyses, and charts"),
    ]:
        sub.add_parser(name, help=help_)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    setup(args.verbose)

    if args.command == "list":
        return _list()

    config = Config.load(args.config) if args.config.exists() else Config.default()

    if args.command == "scrape":
        pipeline.run_scrape(config)
    elif args.command == "analyze":
        pipeline.run_analyze(config)
    elif args.command == "plot":
        pipeline.run_plot(config)
    elif args.command == "run":
        pipeline.run_all(config)
    return 0


def _list() -> int:
    from . import analyze, plot, scrape

    for label, reg in [
        ("extractors", scrape.registry),
        ("analyses", analyze.registry),
        ("charts", plot.registry),
    ]:
        print(f"{label}:")
        for name in reg.names():
            print(f"  - {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
