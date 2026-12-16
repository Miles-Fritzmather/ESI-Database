"""ICP-MS Quant summaries.

BLOD rows arrive as null `value`s and are omitted from every sum. This export
has cations only (no Cl, SO4, alkalinity), so the derived metric is cation
charge in meq/L, not a cation–anion charge-balance error.

Instrument precision, when a QRSD table is present:

    value_sd_µg_L = (QRSD × concentration) / 100
    cation_sd     = sqrt(sum(sd_meq²)) over the same cations
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ...contracts import Table, TableSet
from ..base import Analysis, register

SOURCE = "icpms_quant"
QRSD_SOURCE = "icpms_quant_qrsd"
SD_TABLE = "icpms_quant_sd"

# charge, atomic mass (g/mol). Alkali / alkaline-earth cations in the Quant export.
# meq/L = (µg/L) * charge / (mass * 1000)
CATION_EQUIVALENTS: dict[str, tuple[int, float]] = {
    "Li": (1, 6.941),
    "Na": (1, 22.989769),
    "Mg": (2, 24.305),
    "K": (1, 39.0983),
    "Ca": (2, 40.078),
    "Sr": (2, 87.62),
    "Ba": (2, 137.327),
}
_CHARGE = {k: v[0] for k, v in CATION_EQUIVALENTS.items()}
_MASS = {k: v[1] for k, v in CATION_EQUIVALENTS.items()}

SERIES_ORDER = ("Sample", "Well", "Blank")
WELL_SITES = frozenset({"ackeren", "farm well"})
SD_JOIN = ("source_file", "folder", "sample_id", "analyte", "mass")


def cation_meq(value: pd.Series, analyte: pd.Series) -> pd.Series:
    """Convert µg/L cation concentrations to milliequivalents per litre."""
    charge = analyte.map(_CHARGE)
    mass = analyte.map(_MASS)
    return pd.to_numeric(value, errors="coerce") * charge / (mass * 1000.0)


def concentration_sd(concentration: pd.Series, qrsd: pd.Series) -> pd.Series:
    """Instrument SD in concentration units: (QRSD × concentration) / 100."""
    conc = pd.to_numeric(concentration, errors="coerce")
    pct = pd.to_numeric(qrsd, errors="coerce")
    return conc * pct / 100.0


def _is_well(site: pd.Series) -> pd.Series:
    text = site.astype("string").str.strip()
    return text.str.fullmatch(r"\d+", na=False) | text.str.lower().isin(WELL_SITES)


def _series_name(is_blank: pd.Series, site: pd.Series) -> pd.Series:
    out = pd.Series("Sample", index=is_blank.index, dtype="string")
    out = out.mask(_is_well(site), "Well")
    return out.mask(is_blank.astype(bool), "Blank")


def _plot_date(frame: pd.DataFrame) -> pd.Series:
    """Collection date when Misc Info parsed; otherwise the instrument analysis date."""
    if "sample_date" not in frame.columns:
        return pd.to_datetime(frame["run_date"], errors="coerce")
    collected = pd.to_datetime(frame["sample_date"], errors="coerce")
    analyzed = pd.to_datetime(frame["run_date"], errors="coerce")
    return collected.fillna(analyzed)


def _join_keys(left: pd.DataFrame, right: pd.DataFrame) -> list[str]:
    return [c for c in SD_JOIN if c in left.columns and c in right.columns]


def _rms(series: pd.Series) -> float:
    values = pd.to_numeric(series, errors="coerce").dropna()
    if values.empty:
        return np.nan
    return float(np.sqrt(np.mean(np.square(values.to_numpy(dtype=float)))))


@register("icpms_quant_sd")
class IcpmsQuantSd(Analysis):
    """Per-analyte instrument SD from QRSD: (QRSD × concentration) / 100."""

    requires = (SOURCE, QRSD_SOURCE)
    produces = (SD_TABLE,)

    def apply(self, tables: TableSet) -> list[Table]:
        conc = tables[SOURCE]
        qrsd = tables[QRSD_SOURCE]
        keys = _join_keys(conc.df, qrsd.df)
        right = qrsd.df[keys + ["value"]].rename(columns={"value": "qrsd"})
        merged = conc.df.merge(right, on=keys, how="left")
        merged["concentration"] = merged["value"]
        merged["value"] = concentration_sd(merged["concentration"], merged["qrsd"])
        out = self.derive(
            conc,
            merged,
            name=SD_TABLE,
            grain="sample x analyte",
            formula="value = (QRSD × concentration) / 100; BLOD concentration or QRSD → null",
        )
        out.units = {
            **{k: v for k, v in out.units.items() if k not in {"value", "qrsd", "concentration"}},
            "value": "µg/L",
            "concentration": conc.units.get("value", "µg/L"),
            "qrsd": qrsd.units.get("value", "%"),
        }
        out.labels |= {
            "value": "Standard deviation",
            "concentration": conc.labels.get("value", "Concentration"),
            "qrsd": "QRSD",
        }
        return [out]


@register("icpms_cation_charge")
class IcpmsCationCharge(Analysis):
    """Cation charge (meq/L) per site and plot date.

        per sample: sum(value_ug_L * z / (M * 1000)) over detected Li, Na, Mg, K, Ca, Sr, Ba
        mean       = sample mean of those per-sample sums
        std        = QRSD-propagated RMS when present, else sample SD (null when n < 2)
        plot_date  = collection date when present, else analysis date
    """

    requires = (SOURCE,)
    produces = ("icpms_cation_charge",)

    def apply(self, tables: TableSet) -> list[Table]:
        table = tables[SOURCE]
        df = table.df
        ions = df.loc[df["analyte"].isin(CATION_EQUIVALENTS) & df["value"].notna()].copy()
        ions["meq"] = cation_meq(ions["value"], ions["analyte"])
        ions["meq_sd"] = pd.NA
        if SD_TABLE in tables:
            sd = tables[SD_TABLE].df
            keys = _join_keys(ions, sd)
            sd_vals = sd[keys + ["value"]].rename(columns={"value": "value_sd"})
            ions = ions.merge(sd_vals, on=keys, how="left")
            ions["meq_sd"] = cation_meq(ions["value_sd"], ions["analyte"])

        sample_cols = [
            c
            for c in (
                "source_file",
                "sample_id",
                "folder",
                "site",
                "sample_family",
                "is_blank",
                "sample_date",
                "run_date",
            )
            if c in ions.columns
        ]
        per_sample = (
            ions.groupby(sample_cols, dropna=False, observed=True)
            .apply(_sample_charge, include_groups=False)
            .reset_index()
        )
        per_sample["plot_date"] = _plot_date(per_sample)
        per_sample = per_sample.loc[per_sample["plot_date"].notna()]
        per_sample["series"] = _series_name(per_sample["is_blank"], per_sample["site"])

        group_cols = [
            c
            for c in (
                "source_file",
                "site",
                "series",
                "sample_family",
                "is_blank",
                "plot_date",
            )
            if c in per_sample.columns
        ]
        grouped = (
            per_sample.groupby(group_cols, dropna=False, observed=True)
            .apply(_group_charge, include_groups=False)
            .reset_index()
        )
        grouped["series"] = pd.Categorical(grouped["series"], categories=list(SERIES_ORDER), ordered=True)
        grouped["series"] = grouped["series"].cat.remove_unused_categories()
        grouped = grouped.sort_values(["series", "plot_date", "site"]).reset_index(drop=True)

        used_qrsd = SD_TABLE in tables and per_sample["cation_sd"].notna().any()
        out = self.derive(
            table,
            grouped,
            name="icpms_cation_charge",
            grain="source file x site x plot date",
            formula=(
                "cation_meq=sum(µg/L * z/(M*1000)) over Li,Na,Mg,K,Ca,Sr,Ba; "
                "plot_date=collection date if present else analysis date; "
                + (
                    "std=RMS of QRSD-propagated cation SDs, SD=(QRSD×conc)/100"
                    if used_qrsd
                    else "mean/std across samples of the same site and plot date; BLOD omitted"
                )
            ),
        )
        out.units = {
            **{k: v for k, v in out.units.items() if k not in {"value", "mean", "std"}},
            "mean": "meq/L",
            "std": "meq/L",
        }
        out.labels |= {
            "mean": "Cation charge",
            "std": "Standard deviation",
            "n": "Samples",
            "plot_date": "Date",
            "run_date": table.labels.get("run_date", "Analysis date"),
            "series": "Series",
            "source_file": "Source file",
        }
        return [out]


def _sample_charge(frame: pd.DataFrame) -> pd.Series:
    meq = pd.to_numeric(frame["meq"], errors="coerce")
    sd = pd.to_numeric(frame["meq_sd"], errors="coerce") if "meq_sd" in frame.columns else pd.Series(dtype=float)
    cation_sd = np.nan
    if sd.notna().any():
        cation_sd = float(np.sqrt(np.nansum(np.square(sd.to_numpy(dtype=float)))))
        if not np.isfinite(cation_sd):
            cation_sd = np.nan
    return pd.Series({"cation_meq": float(meq.sum()), "cation_sd": cation_sd})


def _group_charge(frame: pd.DataFrame) -> pd.Series:
    meq = pd.to_numeric(frame["cation_meq"], errors="coerce")
    inst = pd.to_numeric(frame["cation_sd"], errors="coerce") if "cation_sd" in frame.columns else pd.Series(dtype=float)
    n = int(meq.notna().sum())
    mean = float(meq.mean()) if n else np.nan
    if inst.notna().any():
        std = _rms(inst)
    elif n >= 2:
        std = float(meq.std())
    else:
        std = np.nan
    out: dict[str, object] = {"mean": mean, "std": std, "n": n}
    if "run_date" in frame.columns:
        out["run_date"] = pd.to_datetime(frame["run_date"], errors="coerce").min()
    return pd.Series(out)
