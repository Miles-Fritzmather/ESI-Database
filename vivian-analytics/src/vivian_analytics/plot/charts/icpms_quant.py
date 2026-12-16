"""ICP-MS Quant figures. Drawing only — every number is already a column."""

from __future__ import annotations

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from ...contracts import TableSet
from .. import marks
from ..base import Chart, register

CONNECTED = frozenset({"Blank"})


class CationChargeByYear(Chart):
    """Cation milliequivalents vs plot date for one instrument year."""

    requires = ("icpms_cation_charge",)
    run_year: int = 0
    xlabel = "Date"
    subtitle = "Mean ± 1 SD when available, otherwise a point. Linear scale."

    def can_run(self, tables: TableSet) -> bool:
        if not super().can_run(tables):
            return False
        df = tables["icpms_cation_charge"].df
        if "run_date" not in df.columns or not self.run_year:
            return False
        years = pd.to_datetime(df["run_date"], errors="coerce").dt.year
        return bool(years.eq(self.run_year).any())

    def _rows(self, tables: TableSet) -> pd.DataFrame:
        df = tables["icpms_cation_charge"].df
        years = pd.to_datetime(df["run_date"], errors="coerce").dt.year
        return df.loc[years.eq(self.run_year)]

    def draw(self, tables: TableSet, ax: plt.Axes) -> None:
        table = tables["icpms_cation_charge"]
        df = self._rows(tables)
        ax.set_yscale("linear")
        marks.line_series(
            ax,
            df,
            x="plot_date",
            y="mean",
            series="series",
            theme=self.theme,
            label_ends=False,
            yerr="std",
            connect=CONNECTED,
        )
        mean = pd.to_numeric(df["mean"], errors="coerce")
        std = (
            pd.to_numeric(df["std"], errors="coerce").fillna(0)
            if "std" in df.columns
            else 0
        )
        ymax = float(mean.add(std, fill_value=0).max())
        ax.set_ylim(0, ymax * 1.15 if np.isfinite(ymax) and ymax > 0 else 1)
        ax.set_ylabel(table.label("mean"))
        ax.set_xlabel(self.xlabel)


@register("cation_charge_2024")
class CationCharge2024(CationChargeByYear):
    run_year = 2024
    xlabel = "Collection date"
    title = "Cation charge — 2024 Quant"
    subtitle = (
        "x is Misc Info collection date (analysis was 22 Jan 2024). "
        "Sample vs blank; linear scale. Mean ± 1 SD when available."
    )


@register("cation_charge_2025")
class CationCharge2025(CationChargeByYear):
    run_year = 2025
    xlabel = "Date"
    title = "Cation charge — 2025 Quant"
    subtitle = (
        "x is collection date when known, otherwise the instrument acquisition. "
        "Sample (springs) vs well vs blank; linear scale. Mean ± 1 SD when available."
    )
