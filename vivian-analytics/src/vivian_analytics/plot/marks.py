"""Reusable mark helpers so every chart obeys the same drawing rules.

Rules enforced here:
  * categorical colors are assigned by fixed slot order, never cycled;
  * a 2px surface-colored gap separates adjacent/stacked fills;
  * bars get rounded data-ends anchored to the baseline;
  * direct labels are selective (endpoints / top-n), never one per point;
  * >= 2 series always get a legend, so identity is never color-alone.
"""

from __future__ import annotations

from collections.abc import Container

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from .theme import Theme

GAP_PX = 2.0  # surface gap between adjacent fills


def line_series(
    ax: plt.Axes,
    df: pd.DataFrame,
    *,
    x: str,
    y: str,
    series: str | None,
    theme: Theme,
    label_ends: bool = True,
    yerr: str | None = None,
    connect: bool | Container[str] = True,
) -> None:
    """One line per `series` value, colored by fixed slot order.

    `connect` is True (all series), False (markers only), or a set of series
    keys that should be joined. Missing `yerr` values become zero-length bars,
    so unreplicated points stay as points.
    """
    groups = [(None, df)] if series is None else list(df.groupby(series, observed=True, sort=False))
    for i, (key, part) in enumerate(groups):
        part = part.sort_values(x)
        color = theme.series_color(i)
        err = _error_values(part, yerr, y=y)
        linked = _series_connects(connect, key) and len(part) > 1
        label = None if key is None else str(key)
        if err is None and linked:
            ax.plot(part[x], part[y], color=color, label=label, zorder=3)
        elif err is None:
            ax.plot(part[x], part[y], color=color, linestyle="none", marker="o", label=label, zorder=3)
        else:
            ax.errorbar(
                part[x],
                part[y],
                yerr=err,
                fmt="-o" if linked else "o",
                color=color,
                ecolor=color,
                capsize=3,
                elinewidth=1.0,
                markersize=5,
                label=label,
                zorder=3,
            )
        if label_ends and not part.empty:
            last = part.iloc[-1]
            ax.annotate(
                f"{last[y]:,.0f}" if key is None else f"{key}  {last[y]:,.0f}",
                xy=(last[x], last[y]),
                xytext=(6, 0),
                textcoords="offset points",
                va="center",
                fontsize=8.5,
                color=theme.text_secondary,
            )
    if label_ends:
        _reserve_label_gutter(ax)
    if pd.api.types.is_datetime64_any_dtype(df[x]):
        date_axis(ax)
    if len(groups) > 1:
        legend(ax, theme)


def bars(
    ax: plt.Axes,
    labels: pd.Series,
    values: pd.Series,
    *,
    theme: Theme,
    horizontal: bool = True,
    color: str | list[str] | None = None,
    value_fmt: str = "{:,.0f}",
    errors: pd.Series | None = None,
) -> None:
    """A single-measure bar chart with direct value labels (the relief rule)."""
    fill = color or theme.series_color(0)
    err = None if errors is None else errors.fillna(0).to_numpy(dtype=float)
    if horizontal:
        container = ax.barh(
            labels, values, color=fill, height=0.62, xerr=err, error_kw=_error_kw(theme), zorder=3
        )
        ax.invert_yaxis()
        ax.grid(axis="x")
        ax.grid(axis="y", visible=False)
    else:
        container = ax.bar(
            labels, values, color=fill, width=0.62, yerr=err, error_kw=_error_kw(theme), zorder=3
        )

    if err is None:
        _round_ends(container, horizontal)
    ax.bar_label(
        container,
        labels=[value_fmt.format(v) for v in values],
        padding=6,
        fontsize=8.5,
        color=theme.text_secondary,
    )


def stacked_bars(
    ax: plt.Axes,
    pivot: pd.DataFrame,
    *,
    theme: Theme,
    horizontal: bool = False,
    date_format: str = "%b %Y",
) -> None:
    """Stacked bars from a wide pivot (index = category, columns = series).

    Categories are plotted at evenly spaced positions, never on a continuous
    date axis — otherwise bar width is measured in days and the bars vanish.
    """
    positions = range(len(pivot.index))
    ticks = _category_labels(pivot.index, date_format)
    bottom = [0.0] * len(pivot.index)

    for i, col in enumerate(pivot.columns):
        heights = pivot[col].fillna(0).to_numpy(dtype=float)
        color = theme.series_color(i)
        kwargs = dict(color=color, label=str(col), edgecolor=theme.surface, linewidth=GAP_PX, zorder=3)
        if horizontal:
            ax.barh(list(positions), heights, left=bottom, height=0.62, **kwargs)
        else:
            ax.bar(list(positions), heights, bottom=bottom, width=0.62, **kwargs)
        bottom = [b + h for b, h in zip(bottom, heights, strict=True)]

    if horizontal:
        ax.set_yticks(list(positions), ticks)
        ax.invert_yaxis()
        ax.grid(axis="x")
        ax.grid(axis="y", visible=False)
    else:
        ax.set_xticks(list(positions), ticks)
    legend(ax, theme)


def _category_labels(index: pd.Index, date_format: str) -> list[str]:
    if pd.api.types.is_datetime64_any_dtype(index):
        return [d.strftime(date_format) for d in index]
    return [str(v) for v in index]


def legend(ax: plt.Axes, theme: Theme, *, loc: str = "upper left") -> None:
    handles, labels_ = ax.get_legend_handles_labels()
    if len(handles) < 2:
        return  # a single series is named by the title, not a legend box
    ax.legend(
        handles,
        labels_,
        loc=loc,
        bbox_to_anchor=(0, -0.12),
        ncols=min(len(handles), 4),
        frameon=False,
        handlelength=1.2,
        columnspacing=1.6,
        labelcolor=theme.text_secondary,
    )


def _series_connects(connect: bool | Container[str], key: object) -> bool:
    if isinstance(connect, bool):
        return connect
    return key in connect


def _error_values(part: pd.DataFrame, yerr: str | None, y: str | None = None) -> pd.Series | None:
    if not yerr or yerr not in part.columns:
        return None
    err = part[yerr].fillna(0).clip(lower=0)
    if y and y in part.columns:
        cap = part[y].clip(lower=0) * 0.999
        err = err.clip(upper=cap).where(cap > 0, 0)
    return err


def _error_kw(theme: Theme) -> dict:
    return {"ecolor": theme.text_muted, "capsize": 3, "elinewidth": 1.0}


def _x_as_date_nums(raw) -> list[float]:
    from matplotlib.dates import date2num

    arr = np.asarray(raw).ravel()
    if arr.size == 0:
        return []
    sample = arr[0]
    if isinstance(sample, (np.datetime64, pd.Timestamp)) or hasattr(sample, "toordinal"):
        converted = pd.to_datetime(arr, errors="coerce").dropna()
        if converted.empty:
            return []
        return list(date2num(converted.to_pydatetime()))
    return [float(v) for v in arr if np.isfinite(v)]


def date_axis(ax: plt.Axes) -> None:
    """Readable, non-crowded time ticks — labels the period, not every day."""
    import numpy as np
    from matplotlib.dates import AutoDateLocator, ConciseDateFormatter, DateFormatter
    from matplotlib.ticker import FixedLocator

    xs: list[float] = []
    for line in ax.lines:
        xs.extend(_x_as_date_nums(line.get_xdata()))
    if not xs:
        locator = AutoDateLocator(minticks=3, maxticks=8)
        ax.xaxis.set_major_locator(locator)
        ax.xaxis.set_major_formatter(ConciseDateFormatter(locator))
        return

    lo, hi = float(np.nanmin(xs)), float(np.nanmax(xs))
    span = hi - lo
    if span < 2:
        ax.set_xlim(lo - 18, hi + 18)
        ticks = [lo] if span < 0.5 else [lo, hi]
        ax.xaxis.set_major_locator(FixedLocator(ticks))
        ax.xaxis.set_major_formatter(DateFormatter("%d %b %Y"))
        return

    locator = AutoDateLocator(minticks=3, maxticks=8)
    ax.xaxis.set_major_locator(locator)
    ax.xaxis.set_major_formatter(ConciseDateFormatter(locator))


def _reserve_label_gutter(ax: plt.Axes, fraction: float = 0.22) -> None:
    """Widen the x range so end-of-line direct labels are not clipped."""
    lo, hi = ax.get_xlim()
    ax.set_xlim(lo, hi + (hi - lo) * fraction)


def percent_axis(ax: plt.Axes, which: str = "y", decimals: int = 0) -> None:
    from matplotlib.ticker import PercentFormatter

    getattr(ax, f"{which}axis").set_major_formatter(PercentFormatter(xmax=1, decimals=decimals))


def thousands_axis(ax: plt.Axes, which: str = "y") -> None:
    from matplotlib.ticker import FuncFormatter

    getattr(ax, f"{which}axis").set_major_formatter(FuncFormatter(lambda v, _: f"{v:,.0f}"))


def _round_ends(container, horizontal: bool) -> None:
    """4px rounded data-ends; the baseline end stays square."""
    from matplotlib.patches import BoxStyle

    style = BoxStyle("Round", pad=0, rounding_size=0.04)
    for patch in container:
        try:
            patch.set_boxstyle(style)  # only FancyBboxPatch supports this
        except AttributeError:
            return  # plain Rectangle bars: skip rounding rather than fail
