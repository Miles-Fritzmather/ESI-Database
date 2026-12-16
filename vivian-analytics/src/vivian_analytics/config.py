"""Run configuration — one YAML file describes an end-to-end run.

Each stage takes only its own sub-config, so a stage can be driven without the
others ever being constructed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class ScrapeConfig:
    inputs: list[str] = field(default_factory=list)       # globs, relative to root
    extractors: list[str] = field(default_factory=list)   # [] => all registered
    options: dict[str, Any] = field(default_factory=dict) # per-extractor kwargs
    strict: bool = False                                  # raise instead of skip on failure


@dataclass
class AnalyzeConfig:
    steps: list[str] = field(default_factory=list)        # [] => all registered
    options: dict[str, Any] = field(default_factory=dict)
    params: dict[str, Any] = field(default_factory=dict)  # shared constants (rates, targets)


@dataclass
class PlotConfig:
    charts: list[str] = field(default_factory=list)       # [] => all registered
    options: dict[str, Any] = field(default_factory=dict)
    formats: list[str] = field(default_factory=lambda: ["png"])
    dpi: int = 200
    theme: str = "light"                                  # "light" | "dark"


@dataclass
class Paths:
    root: Path = Path(".")
    raw: Path = Path("data/raw")
    interim: Path = Path("data/interim")       # scrape output
    processed: Path = Path("data/processed")   # analyze output
    figures: Path = Path("data/figures")       # plot output

    def resolve(self) -> Paths:
        root = self.root.expanduser().resolve()
        return Paths(
            root=root,
            **{k: (root / getattr(self, k)) for k in ("raw", "interim", "processed", "figures")},
        )


@dataclass
class Config:
    paths: Paths = field(default_factory=Paths)
    scrape: ScrapeConfig = field(default_factory=ScrapeConfig)
    analyze: AnalyzeConfig = field(default_factory=AnalyzeConfig)
    plot: PlotConfig = field(default_factory=PlotConfig)

    @classmethod
    def load(cls, path: str | Path) -> Config:
        raw = yaml.safe_load(Path(path).read_text()) or {}
        paths = Paths(**{k: Path(v) for k, v in (raw.get("paths") or {}).items()})
        if "root" not in (raw.get("paths") or {}):
            paths.root = Path(path).parent.parent
        return cls(
            paths=paths.resolve(),
            scrape=ScrapeConfig(**(raw.get("scrape") or {})),
            analyze=AnalyzeConfig(**(raw.get("analyze") or {})),
            plot=PlotConfig(**(raw.get("plot") or {})),
        )

    @classmethod
    def default(cls, root: str | Path = ".") -> Config:
        return cls(paths=Paths(root=Path(root)).resolve())
