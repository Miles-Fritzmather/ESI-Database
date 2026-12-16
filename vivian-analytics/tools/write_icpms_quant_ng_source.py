"""Write the 2025 ICP-MS Quant (DataFile / 88->88Sr[NG]) paste to data/raw.

    python tools/write_icpms_quant_ng_source.py

Source: dilution-adjusted Quant ppb export from 4 Sep 2025. Collection dates
for VY1–VY61 come from the previous simplified paste; newer samples have none
and plot on the instrument acquisition datetime.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "raw"
FIXTURE = Path(__file__).parent / "fixtures" / "icpms_quant_ng_2025.tsv"

SAMPLE_DATES = {
    "VY1": "7/30/2025",
    "VY2": "7/30/2025",
    "VY3": "7/30/2025",
    "VY4": "7/30/2025",
    "VY5": "7/30/2025",
    "VY6": "7/30/2025",
    "VY7": "7/30/2025",
    "VY8": "7/30/2025",
    "VY9": "7/30/2025",
    "VY10": "8/21/2025",
    "VY11": "8/21/2025",
    "VY12": "8/21/2025",
    "VY13": "8/21/2025",
    "VY14": "8/21/2025",
    "VY15": "8/21/2025",
    "VY16": "8/21/2025",
    "VY17": "8/21/2025",
    "VY18": "8/21/2025",
    "VY19": "8/21/2025",
    "VY20": "8/21/2025",
    "VY21": "8/21/2025",
    "VY22": "8/21/2025",
    "VY23": "8/21/2025",
    "VY24": "8/21/2025",
    "VY25": "8/21/2025",
    "VY26": "8/21/2025",
    "VY27": "8/21/2025",
    "VY28": "8/21/2025",
    "VY29": "8/21/2025",
    "VY30": "8/21/2025",
    "VY31": "8/21/2025",
    "VY32": "8/21/2025",
    "VY33": "8/21/2025",
    "VY34": "8/21/2025",
    "VY35": "8/21/2025",
    "VY36": "8/21/2025",
    "VY37": "8/21/2025",
    "VY38": "8/21/2025",
    "VY39": "8/21/2025",
    "VY40": "8/21/2025",
    "VY41": "8/21/2025",
    "VY42": "8/21/2025",
    "VY43": "8/21/2025",
    "VY44": "8/21/2025",
    "VY45": "5/17/2025",
    "VY46": "5/17/2025",
    "VY47": "5/17/2025",
    "VY48": "5/17/2025",
    "VY49": "5/17/2025",
    "VY50": "5/17/2025",
    "VY51": "5/17/2025",
    "VY52": "2/28/2025",
    "VY53": "2/28/2025",
    "VY54": "2/28/2025",
    "VY55": "2/28/2025",
    "VY56": "2/28/2025",
    "VY57": "8/28/2025",
    "VY58": "8/28/2025",
    "VY59": "8/28/2025",
    "VY60": "8/28/2025",
    "VY61": "8/28/2025",
}


def build(outdir: Path | None = None) -> tuple[Path, Path]:
    outdir = outdir or OUT_DIR
    outdir.mkdir(parents=True, exist_ok=True)
    if not FIXTURE.exists():
        raise FileNotFoundError(f"missing fixture {FIXTURE}")

    df = pd.read_csv(FIXTURE, sep="\t", dtype=str, keep_default_na=False)
    if "SampleName" not in df.columns:
        raise ValueError(f"{FIXTURE.name} has no SampleName column")
    df.insert(
        df.columns.get_loc("Comment") + 1,
        "CollectionDate",
        df["SampleName"].map(SAMPLE_DATES).fillna(""),
    )

    tsv = outdir / "icpms_quant_ng_2025.tsv"
    xlsx = outdir / "icpms_quant_ng_2025.xlsx"
    df.to_csv(tsv, sep="\t", index=False)
    df.to_excel(xlsx, index=False, sheet_name="ICP-MS results")
    return tsv, xlsx


if __name__ == "__main__":
    tsv, xlsx = build(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
    print(tsv)
    print(xlsx)
