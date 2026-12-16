#!/usr/bin/env python3
"""Build Agilent ICP-MS Quant TSV fixture for NG 2025 batch."""

import csv
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent / "icpms_quant_ng_2025.tsv"

HEADER = [
    "DataFile",
    "Acq.Date-Time",
    "Type",
    "Level",
    "SampleName",
    "Comment",
    "VialNumber",
    "TotalDil.",
    "User Dil.",
    "Data:",
    "7->7Li[NG]",
    "11->11B[NG]",
    "23->23Na[NG]",
    "24->24Mg[He]",
    "27->27Al[He]",
    "28->28Si[H2]",
    "31->31P[NG]",
    "39->39K[He]",
    "43->43Ca[NG]",
    "47->47Ti[NG]",
    "51->51V[He]",
    "52->52Cr[He]",
    "55->55Mn[NG]",
    "56->56Fe[He]",
    "60->60Ni[NG]",
    "63->63Cu[NG]",
    "66->66Zn[NG]",
    "75->75As[He]",
    "78->78Se[H2]",
    "85->85Rb[NG]",
    "88->88Sr[NG]",
    "90->90Zr[NG]",
    "95->95Mo[NG]",
    "107->107Ag[NG]",
    "111->111Cd[NG]",
    "118->118Sn[NG]",
    "121->121Sb[NG]",
    "133->133Cs[NG]",
    "137->137Ba[NG]",
    "205->205Tl[NG]",
]

EXPECTED_FIELDS = len(HEADER)
EXPECTED_ROWS = 98


def parse_row(line: str) -> list[str]:
    parts = line.strip().split("|")
    if len(parts) != 37:
        raise ValueError(f"Expected 37 pipe fields, got {len(parts)}: {line[:80]!r}...")
    data_file, acq_dt, sample_name, comment, vial, total_dil, user_dil, *analytes = parts
    return [
        data_file,
        acq_dt,
        "Sample",
        "",
        sample_name,
        comment,
        vial,
        total_dil,
        user_dil,
        "Quant ppb",
        *analytes,
    ]


def load_raw_rows() -> list[str]:
    from _ng_2025_rows import RAW_ROWS

    return RAW_ROWS


def main() -> None:
    rows = [parse_row(line) for line in load_raw_rows()]
    if len(rows) != EXPECTED_ROWS:
        raise SystemExit(f"Expected {EXPECTED_ROWS} rows, got {len(rows)}")

    with OUTPUT.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh, delimiter="\t")
        writer.writerow(HEADER)
        writer.writerows(rows)

    all_valid = True
    with OUTPUT.open(newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh, delimiter="\t")
        for idx, row in enumerate(reader):
            if len(row) != EXPECTED_FIELDS:
                print(f"Row {idx + 1}: expected {EXPECTED_FIELDS} fields, got {len(row)}")
                all_valid = False

    data_rows = len(rows)
    print(f"Wrote {OUTPUT}")
    print(f"Row count: {data_rows}")
    print(f"All rows have {EXPECTED_FIELDS} columns: {all_valid}")


if __name__ == "__main__":
    main()
