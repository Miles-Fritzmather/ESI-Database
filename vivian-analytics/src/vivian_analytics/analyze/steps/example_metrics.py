"""TEMPLATE analysis steps — copy these to add real calculations.

Two shapes cover almost everything:
  * `AddDerivedColumns` — same grain in, same grain out, new columns.
  * `Aggregate`         — coarser grain out (a new table).

Keep each step small enough that its docstring can state the formula.
"""

from __future__ import annotations

import pandas as pd

from ...contracts import Table, TableSet
from ..base import Analysis, register

SOURCE = "example_sheet__q3_summary"


@register("period_growth")
class PeriodGrowth(Analysis):
    """Period-over-period change per region.

        delta = value - value.shift(1)
        pct_change = delta / value.shift(1)
        indexed = value / first(value) * 100
    """

    requires = (SOURCE,)
    produces = (SOURCE,)

    group_by = "region"
    order_by = "period"
    value = "value"

    def apply(self, tables: TableSet) -> list[Table]:
        table = tables[SOURCE]
        df = table.df.sort_values([self.group_by, self.order_by]).copy()
        grp = df.groupby(self.group_by, observed=True)[self.value]

        df["delta"] = grp.diff()
        df["pct_change"] = grp.pct_change()
        df["indexed"] = df[self.value] / grp.transform("first") * 100.0

        out = table.with_df(df.reset_index(drop=True))
        out.units |= {"pct_change": "ratio", "indexed": "index (first period = 100)"}
        out.labels |= {"delta": "Change vs. prior period", "pct_change": "% change"}
        return [out]


@register("share_of_total")
class ShareOfTotal(Analysis):
    """Each region's share of the all-region total, within each period.

        share = value / sum(value) over period
    """

    requires = (SOURCE,)
    produces = (SOURCE,)

    def apply(self, tables: TableSet) -> list[Table]:
        table = tables[SOURCE]
        df = table.df.copy()
        df["share"] = df["value"] / df.groupby("period", observed=True)["value"].transform("sum")
        out = table.with_df(df)
        out.units |= {"share": "ratio"}
        out.labels |= {"share": "Share of period total"}
        return [out]


@register("region_summary")
class RegionSummary(Analysis):
    """Collapse to one row per region: totals, mean, spread, and trend."""

    requires = (SOURCE,)
    produces = ("region_summary",)

    def apply(self, tables: TableSet) -> list[Table]:
        table = tables[SOURCE]
        df = table.df

        summary = (
            df.groupby("region", observed=True)
            .agg(
                total=("value", "sum"),
                mean=("value", "mean"),
                std=("value", "std"),
                periods=("period", "nunique"),
                first_value=("value", "first"),
                last_value=("value", "last"),
            )
            .reset_index()
        )
        summary["overall_growth"] = summary["last_value"] / summary["first_value"] - 1.0
        summary["cv"] = summary["std"] / summary["mean"]
        summary = summary.sort_values("total", ascending=False).reset_index(drop=True)

        out = self.derive(
            table,
            summary,
            name="region_summary",
            grain="region",
            formula="total=sum(value); overall_growth=last/first-1; cv=std/mean",
        )
        out.units |= {"overall_growth": "ratio"}
        out.labels |= {
            "total": "Total value",
            "mean": "Mean per period",
            "overall_growth": "Growth, first to last period",
            "cv": "Coefficient of variation",
        }
        return [out]


@register("period_totals")
class PeriodTotals(Analysis):
    """One row per period: total across regions plus a rolling mean."""

    requires = (SOURCE,)
    produces = ("period_totals",)

    window = 3

    def apply(self, tables: TableSet) -> list[Table]:
        table = tables[SOURCE]
        window = int(self.options.get("window", self.window))

        totals = (
            table.df.groupby("period", observed=True)["value"]
            .sum()
            .reset_index(name="total")
            .sort_values("period")
        )
        totals[f"rolling_{window}"] = totals["total"].rolling(window, min_periods=1).mean()

        out = self.derive(table, totals.reset_index(drop=True), name="period_totals", grain="period")
        out.labels |= {"total": "Total across regions", f"rolling_{window}": f"{window}-period mean"}
        return [out]


def pct(series: pd.Series, digits: int = 1) -> pd.Series:
    """Shared formatting helper — analysis stays numeric, formatting is opt-in."""
    return (series * 100).round(digits)
