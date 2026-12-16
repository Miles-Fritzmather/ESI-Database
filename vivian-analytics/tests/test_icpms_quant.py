from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from openpyxl import Workbook

from vivian_analytics import analyze, plot, scrape
from vivian_analytics.analyze.steps.icpms_quant import cation_meq, concentration_sd
from vivian_analytics.config import AnalyzeConfig, PlotConfig, ScrapeConfig
from vivian_analytics.contracts import Provenance, Table, TableSet
from vivian_analytics.scrape.extractors.icpms_quant import (
    parse_sample,
    parse_sample_date,
    wide_to_long,
    wide_to_long_ng,
)

ICPMS_STEPS = ["icpms_cation_charge"]
ICPMS_CHARTS = ["cation_charge_2024", "cation_charge_2025"]


def _write_fixture(path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "ICP-MS results"
    ws.append(
        [
            "Folder:",
            "Sample:",
            "Misc Info:",
            "Date:",
            "Time:",
            "ALS Vial:",
            "Method:",
            "Data:",
            "Li / 7 [#3]",
            "Ca / 40 [#2]",
            "Mg / 24 [#1]",
            "Sr / 88 [#3]",
            "Al / 27 [#3]",
            "P / 31 [#3]",
        ]
    )
    ws.append(
        [
            "023SMPL.D#",
            "1_RCNW-3",
            45234,
            "1/22/24",
            "12:35",
            3101,
            "Uber_v7.M",
            "Quant",
            1.297,
            9592,
            3380,
            446,
            "BLOD",
            "BLOD",
        ]
    )
    ws.append(
        [
            "039SMPL.D#",
            "14_CWN DI Blank",
            "5/20-21/2023",
            "1/22/24",
            "14:19",
            3202,
            "Uber_v7.M",
            "Quant",
            "BLOD",
            31.6,
            "BLOD",
            "BLOD",
            "BLOD",
            "BLOD",
        ]
    )
    ws.append(
        [
            "054SMPL.D#",
            "26_CWN HOW",
            "9/2-3/2023",
            "1/22/24",
            "15:57",
            3302,
            "Uber_v7.M",
            "Quant",
            0.2259,
            7151,
            2753,
            16.83,
            "BLOD",
            "BLOD",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def test_parse_sample_groups_cwn_and_blanks():
    grab = parse_sample("1_RCNW-3")
    assert grab["site"] == "RCNW-3"
    assert grab["sample_family"] == "grab"
    assert grab["is_blank"] is False

    blank = parse_sample("14_CWN DI Blank")
    assert blank["site"] == "Blank"
    assert blank["is_blank"] is True
    assert parse_sample("MS Blank")["is_blank"] is True
    assert parse_sample("Blank")["site"] == "Blank"
    assert parse_sample("Method analysis 1")["is_blank"] is True
    assert parse_sample("MS EC CP")["site"] == "Elder Creek Convergence Pool"
    assert parse_sample("MS RCN W3 Rep")["site"] == "RCNW-3"
    assert parse_sample("MS RCN Water 3 Rep")["site"] == "RCNW-3"
    assert parse_sample(5747313.0)["site"] == "5747313"
    assert parse_sample("MS 5747602")["site"] == "5747602"

    how = parse_sample("26_CWN HOW")
    assert how["site"] == "CWN HOW"
    assert how["sample_family"] == "cwn"

    rep = parse_sample("49_CWN Rep 1")
    assert rep["site"] == "CWN BD"


def test_parse_sample_date_ranges_and_serials():
    assert parse_sample_date("5/20-21/2023") == pd.Timestamp("2023-05-20")
    assert parse_sample_date("9/30-10/2/2023") == pd.Timestamp("2023-09-30")
    assert parse_sample_date("12/6-8/3023") == pd.Timestamp("2023-12-06")
    assert parse_sample_date(45234) == pd.Timestamp("2023-11-04")
    assert pd.isna(parse_sample_date(41385))  # lab code, not a 2020s Excel serial


def test_wide_to_long_turns_blod_into_null():
    wide = pd.DataFrame(
        {
            "Folder:": ["023SMPL.D#"],
            "Sample:": ["1_RCNW-3"],
            "Misc Info:": [45234],
            "Date:": ["1/22/24"],
            "Time:": ["12:35"],
            "ALS Vial:": [3101],
            "Method:": ["Uber_v7.M"],
            "Data:": ["Quant"],
            "Li / 7 [#3]": [1.297],
            "Al / 27 [#3]": ["BLOD"],
        }
    )
    long = wide_to_long(wide)
    li = long.loc[long["analyte"] == "Li"].iloc[0]
    al = long.loc[long["analyte"] == "Al"].iloc[0]
    assert li["value"] == pytest.approx(1.297)
    assert bool(li["detected"]) is True
    assert pd.isna(al["value"])
    assert bool(al["detected"]) is False


def _write_ng_fixture(path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "ICP-MS results"
    ws.append(
        [
            "SampleName",
            "Comment",
            "Date",
            "88->88Sr[NG]",
            "43->43Ca[NG]",
            "24->24Mg[He]",
            "Sr",
            "Ca",
            "Mg",
            "7->7Li[NG]",
            "137->137Ba[NG]",
        ]
    )
    ws.append(
        [
            "VY1",
            "MS EC CP",
            "7/30/2025",
            3238.297399,
            105859.4794,
            38015.26016,
            3.2383,
            105.8595,
            38.0153,
            12.78673978,
            51.78326606,
        ]
    )
    ws.append(
        [
            "VY26",
            "MS Blank",
            "8/21/2025",
            0.091,
            16.476,
            1.308,
            0.0001,
            0.0165,
            0.0013,
            "BLOD",
            0.902,
        ]
    )
    ws.append(
        [
            "VY57",
            "Method analysis 1",
            "8/28/2025",
            0.031,
            0.463,
            0.245,
            0,
            0.0005,
            0.0002,
            "BLOD",
            "BLOD",
        ]
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def test_wide_to_long_ng_uses_isotope_channels_not_mg_l_duplicates():
    wide = pd.DataFrame(
        {
            "SampleName": ["VY1"],
            "Comment": ["MS EC CP"],
            "Date": ["7/30/2025"],
            "43->43Ca[NG]": [105859.4794],
            "Ca": [105.8595],
            "7->7Li[NG]": ["BLOD"],
        }
    )
    long = wide_to_long_ng(wide)
    assert set(long["analyte"]) == {"Ca", "Li"}
    ca = long.loc[long["analyte"] == "Ca"].iloc[0]
    assert ca["value"] == pytest.approx(105859.4794)
    assert ca["site"] == "Elder Creek Convergence Pool"
    assert ca["sample_id"] == "VY1"
    assert ca["run_date"] == pd.Timestamp("2025-07-30")
    assert pd.isna(long.loc[long["analyte"] == "Li", "value"].iloc[0])


def test_wide_to_long_ng_reads_acq_datetime_dilution_and_datafile():
    wide = pd.DataFrame(
        {
            "DataFile": ["046SMPL.d"],
            "Acq.Date-Time": ["9/4/2025 11:25"],
            "Type": ["Sample"],
            "Level": [None],
            "SampleName": ["VY1"],
            "Comment": ["MS EC CP"],
            "VialNumber": [301],
            "TotalDil.": [1],
            "User Dil.": [10.10011041],
            "Data:": ["Quant ppb"],
            "CollectionDate": ["7/30/2025"],
            "7->7Li[NG]": [12.78673978],
            "43->43Ca[NG]": [105859.4794],
        }
    )
    long = wide_to_long_ng(wide)
    li = long.loc[long["analyte"] == "Li"].iloc[0]
    assert li["folder"] == "046SMPL.d"
    assert li["run_date"] == pd.Timestamp("2025-09-04 11:25")
    assert li["als_vial"] == 301
    assert li["dilution_factor"] == pytest.approx(10.10011041)
    assert li["total_dilution"] == 1
    assert li["data_type"] == "Quant ppb"
    assert li["sample_date"] == pd.Timestamp("2025-07-30")
    assert li["value"] == pytest.approx(12.78673978)


def test_ng_extractor_splits_qrsd_block_into_second_table(tmp_path: Path):
    path = tmp_path / "quant_and_qrsd.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "ICP-MS results"
    ws.append(["Dilution-factor adjusted concentrations (ppb)"])
    header = [
        "DataFile",
        "Acq.Date-Time",
        "SampleName",
        "Comment",
        "User Dil.",
        "Data:",
        "7->7Li[NG]",
        "43->43Ca[NG]",
    ]
    ws.append(header)
    ws.append(["046SMPL.d", "9/4/2025 11:25", "VY1", "MS EC CP", 10.1, "Quant ppb", 12.78673978, 105859.4794])
    ws.append([])
    ws.append(["QRSD (%)"])
    ws.append(header)
    ws.append(["046SMPL.d", "9/4/2025 11:25", "VY1", "MS EC CP", 10.1, "QRSD", 2.5, 1.0])
    wb.save(path)

    tables = scrape.run(
        ScrapeConfig(inputs=["*.xlsx"], extractors=["icpms_quant_ng"], strict=True),
        root=path.parent,
    )
    assert set(tables) >= {"icpms_quant", "icpms_quant_qrsd"}
    conc = tables["icpms_quant"].df
    qrsd = tables["icpms_quant_qrsd"].df
    li_conc = conc.loc[conc["analyte"].eq("Li")].iloc[0]
    li_qrsd = qrsd.loc[qrsd["analyte"].eq("Li")].iloc[0]
    assert li_conc["value"] == pytest.approx(12.78673978)
    assert li_qrsd["value"] == pytest.approx(2.5)
    assert tables["icpms_quant_qrsd"].units["value"] == "%"


def test_ng_extractor_and_old_extractor_concat(tmp_path: Path):
    old = _write_fixture(tmp_path / "old.xlsx")
    new = _write_ng_fixture(tmp_path / "ng.xlsx")
    tables = scrape.run(
        ScrapeConfig(
            inputs=["*.xlsx"],
            extractors=["icpms_quant", "icpms_quant_ng"],
            strict=True,
        ),
        root=old.parent,
    )
    df = tables["icpms_quant"].df
    assert set(df["source_file"]) == {old.name, new.name}
    assert "Elder Creek Convergence Pool" in set(df["site"])
    assert df.loc[df["sample_id"].eq("VY57"), "is_blank"].all()
    ca_new = df.loc[(df["sample_id"].eq("VY1")) & (df["analyte"].eq("Ca"))].iloc[0]
    assert ca_new["value"] == pytest.approx(105859.4794)


def test_extractor_emits_tidy_long_table(tmp_path: Path):
    book = _write_fixture(tmp_path / "icpms.xlsx")
    tables = scrape.run(
        ScrapeConfig(inputs=["*.xlsx"], extractors=["icpms_quant"], strict=True),
        root=book.parent,
    )
    df = tables["icpms_quant"].df
    assert set(df.columns) >= {"sample_id", "site", "analyte", "mass", "value", "detected"}
    al = df.loc[df["analyte"] == "Al"]
    assert al["value"].isna().all()
    assert not al["detected"].any()
    ca = df.loc[(df["analyte"] == "Ca") & (df["site"] == "RCNW-3")].iloc[0]
    assert ca["value"] == pytest.approx(9592)
    assert df.loc[df["is_blank"], "site"].eq("Blank").all()


def test_concentration_sd_is_qrsd_times_concentration_over_100():
    conc = pd.Series([100.0, 12.78673978, pd.NA])
    qrsd = pd.Series([2.5, 10.0, 3.0])
    sd = concentration_sd(conc, qrsd)
    assert sd.tolist() == pytest.approx([2.5, 1.278673978, float("nan")], nan_ok=True)


def test_quant_sd_table_and_cation_charge_use_qrsd_formula():
    quant = pd.DataFrame(
        {
            "source_file": ["ng.xlsx"] * 4,
            "folder": ["046SMPL.d"] * 4,
            "sample_id": ["VY1"] * 4,
            "site": ["Elder Creek Convergence Pool"] * 4,
            "sample_family": ["grab"] * 4,
            "is_blank": [False] * 4,
            "analyte": ["Ca", "Mg", "Na", "Si"],
            "mass": [43, 24, 23, 28],
            "value": [40078.0, 24305.0, 22989.769, 8000.0],
            "run_date": [pd.Timestamp("2025-09-04")] * 4,
        }
    )
    qrsd = quant.copy()
    qrsd["value"] = [1.0, 2.0, 4.0, 50.0]  # percent; Si is ignored in cation charge
    tables = TableSet(
        [
            Table(
                name="icpms_quant",
                df=quant,
                provenance=Provenance(source="fixture", producer="test"),
                units={"value": "µg/L"},
            ),
            Table(
                name="icpms_quant_qrsd",
                df=qrsd,
                provenance=Provenance(source="fixture", producer="test"),
                units={"value": "%"},
            ),
        ]
    )
    out = analyze.run(tables, AnalyzeConfig(steps=["icpms_quant_sd", "icpms_cation_charge"]))
    sd = out["icpms_quant_sd"].df.set_index("analyte")
    assert sd.loc["Ca", "value"] == pytest.approx(400.78)
    assert sd.loc["Mg", "value"] == pytest.approx(486.1)

    charge = out["icpms_cation_charge"].df.iloc[0]
    # meq: Ca 2, Mg 2, Na 1; sd_meq = (qrsd/100)*meq → 0.02, 0.04, 0.04
    assert charge["mean"] == pytest.approx(5.0)
    assert charge["std"] == pytest.approx((0.02**2 + 0.04**2 + 0.04**2) ** 0.5)
    assert charge["n"] == 1


def test_cation_meq_converts_ug_l_with_charge():
    # 40.078 mg/L Ca2+ = 2 meq/L; 24.305 mg/L Mg2+ = 2 meq/L
    values = pd.Series([40078.0, 24305.0, 22989.769])
    analytes = pd.Series(["Ca", "Mg", "Na"])
    meq = cation_meq(values, analytes)
    assert meq.tolist() == pytest.approx([2.0, 2.0, 1.0])


def test_cation_charge_sums_ions_and_keeps_std_only_when_replicated():
    df = pd.DataFrame(
        {
            "sample_id": ["how-a", "how-a", "how-b", "how-b", "grab-1", "grab-1", "blank-1", "blank-1"],
            "site": ["CWN HOW", "CWN HOW", "CWN HOW", "CWN HOW", "RCNW-3", "RCNW-3", "Blank", "Blank"],
            "sample_family": ["cwn", "cwn", "cwn", "cwn", "grab", "grab", "blank", "blank"],
            "is_blank": [False, False, False, False, False, False, True, True],
            "analyte": ["Ca", "Mg", "Ca", "Mg", "Ca", "Si", "Ca", "Mg"],
            "value": [40078.0, pd.NA, 40078.0, 24305.0, 40078.0, 999.0, 40.078, pd.NA],
            "run_date": [pd.Timestamp("2024-01-22")] * 8,
        }
    )
    tables = TableSet(
        [
            Table(
                name="icpms_quant",
                df=df,
                provenance=Provenance(source="fixture", producer="test"),
                units={"value": "µg/L"},
            )
        ]
    )
    out = analyze.run(tables, AnalyzeConfig(steps=["icpms_cation_charge"]))
    charge = out["icpms_cation_charge"].df.set_index("site")

    how = charge.loc["CWN HOW"]
    assert how["mean"] == pytest.approx(3.0)  # (2.0 + 4.0) / 2
    assert how["std"] == pytest.approx(pd.Series([2.0, 4.0]).std())
    assert how["n"] == 2
    assert how["series"] == "Sample"
    assert how["plot_date"] == pd.Timestamp("2024-01-22")

    grab = charge.loc["RCNW-3"]
    assert grab["mean"] == pytest.approx(2.0)
    assert pd.isna(grab["std"])
    assert grab["n"] == 1
    assert grab["series"] == "Sample"

    blank = charge.loc["Blank"]
    assert blank["mean"] == pytest.approx(0.002)
    assert pd.isna(blank["std"])
    assert blank["series"] == "Blank"


def test_cation_charge_uses_collection_date_and_marks_wells():
    df = pd.DataFrame(
        {
            "sample_id": ["how-may", "how-sep", "well-1", "blank-1"],
            "site": ["CWN HOW", "CWN HOW", "Ackeren", "Blank"],
            "sample_family": ["cwn", "cwn", "grab", "blank"],
            "is_blank": [False, False, False, True],
            "analyte": ["Ca", "Ca", "Ca", "Ca"],
            "value": [40078.0, 40078.0, 40078.0, 40.078],
            "sample_date": [
                pd.Timestamp("2023-05-20"),
                pd.Timestamp("2023-09-02"),
                pd.NaT,
                pd.NaT,
            ],
            "run_date": [pd.Timestamp("2024-01-22")] * 4,
        }
    )
    tables = TableSet(
        [
            Table(
                name="icpms_quant",
                df=df,
                provenance=Provenance(source="fixture", producer="test"),
                units={"value": "µg/L"},
            )
        ]
    )
    charge = analyze.run(tables, AnalyzeConfig(steps=["icpms_cation_charge"]))["icpms_cation_charge"].df
    how = charge.loc[charge["site"].eq("CWN HOW")].sort_values("plot_date")
    assert list(how["plot_date"]) == [pd.Timestamp("2023-05-20"), pd.Timestamp("2023-09-02")]
    assert how["n"].tolist() == [1, 1]
    well = charge.loc[charge["site"].eq("Ackeren")].iloc[0]
    assert well["series"] == "Well"
    assert well["plot_date"] == pd.Timestamp("2024-01-22")


def test_icpms_charts_render(tmp_path: Path):
    old = _write_fixture(tmp_path / "icpms_quant_2024-01-22.xlsx")
    _write_ng_fixture(tmp_path / "icpms_quant_ng_2025.xlsx")
    scraped = scrape.run(
        ScrapeConfig(
            inputs=["*.xlsx"],
            extractors=["icpms_quant", "icpms_quant_ng"],
            strict=True,
        ),
        root=old.parent,
    )
    tables = analyze.run(scraped, AnalyzeConfig(steps=ICPMS_STEPS))
    written = plot.run(tables, PlotConfig(dpi=72, charts=ICPMS_CHARTS), tmp_path)
    assert {p.stem for p in written} == set(ICPMS_CHARTS)
    assert all(p.exists() and p.stat().st_size > 0 for p in written)


def test_cation_charge_ylim_includes_error_bars():
    import matplotlib.pyplot as plt

    from vivian_analytics.plot.charts.icpms_quant import CationCharge2024
    from vivian_analytics.plot.theme import LIGHT

    df = pd.DataFrame(
        {
            "site": ["HOW"],
            "series": ["Sample"],
            "sample_family": ["cwn"],
            "is_blank": [False],
            "plot_date": [pd.Timestamp("2024-01-13")],
            "mean": [3.0],
            "std": [1.41],
            "n": [2],
            "run_date": [pd.Timestamp("2024-01-22")],
        }
    )
    tables = TableSet(
        {
            "icpms_cation_charge": Table(
                name="icpms_cation_charge",
                df=df,
                provenance=Provenance(source="test"),
                labels={"mean": "Cation charge (meq/L)"},
            )
        }
    )
    fig, ax = plt.subplots()
    CationCharge2024(LIGHT).draw(tables, ax)
    _, top = ax.get_ylim()
    plt.close(fig)
    assert top == pytest.approx((3.0 + 1.41) * 1.15)
