"""Chart theme: one place for palette, typography, and axis styling.

The categorical order below is fixed and validated — assign slots in order,
never cycle, never re-order per chart. Past 8 series, fold to "Other" or facet.
Scatter/bubble/small-multiple forms cap at the first 3 slots.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import matplotlib as mpl
import matplotlib.pyplot as plt


@dataclass(frozen=True)
class Theme:
    name: str
    surface: str
    text_primary: str
    text_secondary: str
    text_muted: str
    grid: str
    categorical: tuple[str, ...]
    sequential: tuple[str, ...]
    diverging: tuple[str, str, str]          # low, midpoint, high
    status: dict[str, str] = field(default_factory=dict)

    def series_color(self, index: int) -> str:
        if index >= len(self.categorical):
            raise ValueError(
                f"{index + 1} series requested but only {len(self.categorical)} categorical slots "
                'exist — fold the tail into "Other" or facet into small multiples.'
            )
        return self.categorical[index]

    def colors(self, n: int) -> list[str]:
        return [self.series_color(i) for i in range(n)]


LIGHT = Theme(
    name="light",
    surface="#fcfcfb",
    text_primary="#0b0b0b",
    text_secondary="#52514e",
    text_muted="#84837c",
    grid="#e3e2df",
    categorical=("#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#4a3aa7", "#e34948"),
    sequential=("#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"),
    diverging=("#2a78d6", "#f0efec", "#e34948"),
    status={"good": "#008300", "warning": "#eda100", "serious": "#eb6834", "critical": "#e34948"},
)

DARK = Theme(
    name="dark",
    surface="#1a1a19",
    text_primary="#ffffff",
    text_secondary="#c3c2b7",
    text_muted="#8f8e85",
    grid="#383835",
    categorical=("#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300", "#9085e9", "#e66767"),
    sequential=("#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"),
    diverging=("#3987e5", "#383835", "#e66767"),
    status={"good": "#008300", "warning": "#c98500", "serious": "#d95926", "critical": "#e66767"},
)

THEMES = {"light": LIGHT, "dark": DARK}


def get(name: str) -> Theme:
    try:
        return THEMES[name]
    except KeyError:
        raise KeyError(f"unknown theme {name!r}; available: {sorted(THEMES)}") from None


def apply(theme: Theme, *, dpi: int = 200) -> None:
    """Install the theme into matplotlib's global rcParams."""
    mpl.rcParams.update(
        {
            "figure.dpi": dpi,
            "savefig.dpi": dpi,
            "figure.facecolor": theme.surface,
            "savefig.facecolor": theme.surface,
            "savefig.bbox": "tight",
            "axes.facecolor": theme.surface,
            "axes.edgecolor": theme.grid,
            "axes.linewidth": 0.8,
            "axes.labelcolor": theme.text_secondary,
            "axes.labelsize": 9,
            "axes.titlesize": 12,
            "axes.titleweight": "semibold",
            "axes.titlecolor": theme.text_primary,
            "axes.titlelocation": "left",
            "axes.titlepad": 12,
            "axes.grid": True,
            "axes.grid.axis": "y",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.prop_cycle": mpl.cycler(color=list(theme.categorical)),
            "grid.color": theme.grid,
            "grid.linewidth": 0.8,
            "grid.alpha": 1.0,
            "xtick.color": theme.text_muted,
            "ytick.color": theme.text_muted,
            "xtick.labelsize": 8.5,
            "ytick.labelsize": 8.5,
            "xtick.direction": "out",
            "ytick.major.size": 0,
            "xtick.major.size": 3,
            "legend.frameon": False,
            "legend.fontsize": 8.5,
            "legend.labelcolor": theme.text_secondary,
            "lines.linewidth": 2.0,
            "lines.markersize": 5,
            "lines.solid_capstyle": "round",
            "font.size": 9.5,
            "font.family": "sans-serif",
            "font.sans-serif": ["Inter", "Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        }
    )


def titles(ax: plt.Axes, title: str, subtitle: str | None, theme: Theme) -> None:
    """Left-aligned title with an optional plain-language subtitle beneath it."""
    ax.set_title(title, loc="left", color=theme.text_primary, fontsize=12, fontweight="semibold", pad=22)
    if subtitle:
        ax.annotate(
            subtitle,
            xy=(0, 1), xycoords="axes fraction",
            xytext=(0, 8), textcoords="offset points",
            ha="left", va="bottom",
            color=theme.text_secondary, fontsize=9,
        )
