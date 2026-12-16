"""TEMPLATE charts — copy these to add real figures.

Pick the form from the data's job:
  * magnitude across categories -> horizontal bars, sorted, direct-labelled
  * change over time            -> line, one line per entity, endpoints labelled
  * composition                 -> stacked bars (never a pie past 3 slices)
  * a single headline number    -> a stat tile, not a chart

Hard rules (see the theme module): one y-axis per chart — never dual-axis;
colors follow the entity, not its rank; >= 2 series always carry a legend.
"""

from __future__ import annotations

import matplotlib.pyplot as plt

from ...contracts import TableSet
from .. import marks
from ..base import Chart, register

SERIES = "example_sheet__q3_summary"
MAX_SERIES = 8


@register("region_totals")
class RegionTotals(Chart):
    """Magnitude across categories: total per region, largest first."""

    requires = ("region_summary",)
    title = "Total by region"
    subtitle = "Sum across all reported periods"
    figsize = (7.5, 4.0)

    def draw(self, tables: TableSet, ax: plt.Axes) -> None:
        table = tables["region_summary"]
        df = table.df.sort_values("total", ascending=False)
        marks.bars(ax, df["region"], df["total"], theme=self.theme, horizontal=True)
        marks.thousands_axis(ax, "x")
        ax.set_xlabel(table.label("total"))


@register("totals_over_time")
class TotalsOverTime(Chart):
    """Change over time, single series — titled, so no legend box."""

    requires = ("period_totals",)
    title = "Total across all regions"
    subtitle = "Monthly total with a 3-period rolling mean"

    def draw(self, tables: TableSet, ax: plt.Axes) -> None:
        df = tables["period_totals"].df.sort_values("period")
        marks.line_series(ax, df, x="period", y="total", series=None, theme=self.theme)
        if "rolling_3" in df:
            ax.plot(
                df["period"], df["rolling_3"],
                color=self.theme.text_muted, linewidth=1.5, linestyle=(0, (4, 3)),
                label="3-period mean", zorder=2,
            )
            marks.legend(ax, self.theme)
        marks.thousands_axis(ax)
        ax.set_xlabel("")


@register("region_trends")
class RegionTrends(Chart):
    """Change over time, one line per region. Caps the series count."""

    requires = (SERIES,)
    title = "Trend by region"
    subtitle = "Reported value per period"

    def draw(self, tables: TableSet, ax: plt.Axes) -> None:
        table = tables[SERIES]
        df = table.df
        top = df.groupby("region", observed=True)["value"].sum().nlargest(MAX_SERIES).index
        df = df[df["region"].isin(top)]
        marks.line_series(ax, df, x="period", y="value", series="region", theme=self.theme)
        marks.thousands_axis(ax)
        ax.set_ylabel(table.label("value"))
        ax.set_xlabel("")


@register("region_mix")
class RegionMix(Chart):
    """Composition over time: each region's share of the period total."""

    requires = (SERIES,)
    title = "Share of total by region"
    subtitle = "Each period sums to 100%"

    def draw(self, tables: TableSet, ax: plt.Axes) -> None:
        df = tables[SERIES].df
        if "share" not in df.columns:
            raise KeyError("region_mix needs a 'share' column — run the share_of_total analysis step")
        pivot = df.pivot_table(index="period", columns="region", values="share", observed=True).fillna(0)
        marks.stacked_bars(ax, pivot, theme=self.theme)
        marks.percent_axis(ax)
        ax.set_xlabel("")
