"""Banner HS MASTER sheet -> the urban-watershed column layout -> canonical rows.

Sheet "MASTER", same four header rows as the urban master (data starts on
Excel row 5). Banner has 104 columns. It is the urban layout except:

- Excel columns 7 and 8 are extra and ignored. They sit between
  ``collection_datetime`` (Excel 6) and ``filtered_unfiltered`` (Excel 9).
- There is no Samplers column. Urban index 65 (``samplers``) is left empty,
  and every urban column after it is read from ``excel index = urban index + 1``.

Both Banner files (``.xlsx`` and version 1) use this same shift. They differ
only in the sample-key prefix and the default report reference.
"""

from __future__ import annotations

import pandas as pd  # type: ignore

from .master_extractor import URBAN_MASTER_COLUMN_NAMES, urban_master_dataframe_to_canonical

SHEET = "MASTER"
HEADER_ROWS = 4
BANNER_WIDTH = 104

# Excel indexes present in Banner that the urban layout does not have.
SKIPPED_EXCEL_COLUMNS = (7, 8)

# Urban column with no Banner source. Index is checked against the urban list at import.
ABSENT_URBAN_INDEX = 65  # samplers


def excel_index_for_urban_column(urban_index: int) -> int | None:
    """Banner Excel index for one urban-layout column, or None if Banner lacks it.

    urban 0..6   -> excel 0..6
    urban 7..64  -> excel 9..66     (skip Excel 7 and 8)
    urban 65     -> no source       (samplers)
    urban 66..   -> excel index + 1 (the two inserted columns, minus the absent one)
    """
    if urban_index < 0 or urban_index >= len(URBAN_MASTER_COLUMN_NAMES):
        raise IndexError(urban_index)
    if urban_index < SKIPPED_EXCEL_COLUMNS[0]:
        return urban_index
    if urban_index < ABSENT_URBAN_INDEX:
        return urban_index + len(SKIPPED_EXCEL_COLUMNS)
    if urban_index == ABSENT_URBAN_INDEX:
        return None
    return urban_index + 1


def _banner_raw_to_urban_master(df_raw: pd.DataFrame) -> pd.DataFrame:
    ncols = df_raw.shape[1]
    if ncols != BANNER_WIDTH:
        raise ValueError(f"Banner MASTER expected {BANNER_WIDTH} columns, got {ncols}")
    n = len(df_raw)
    data: dict[str, list] = {}
    for urban_index, name in enumerate(URBAN_MASTER_COLUMN_NAMES):
        excel_index = excel_index_for_urban_column(urban_index)
        if excel_index is None:
            series = pd.Series([None] * n, index=df_raw.index)
        else:
            series = df_raw.iloc[:, excel_index]
        data[name] = list(series.values)
    df = pd.DataFrame(data, index=df_raw.index)
    df["collection_datetime"] = pd.to_datetime(df["collection_datetime"], errors="coerce")
    df["cation_analysis_date"] = pd.to_datetime(df["cation_analysis_date"], errors="coerce")
    df["anion_analysis_date"] = pd.to_datetime(df["anion_analysis_date"], errors="coerce")
    return df


def _parse(xlsx_path: str, sample_key_prefix: str, report_reference: str) -> pd.DataFrame:
    df_raw = pd.read_excel(xlsx_path, sheet_name=SHEET, header=None).iloc[HEADER_ROWS:].copy()
    return urban_master_dataframe_to_canonical(
        _banner_raw_to_urban_master(df_raw), sample_key_prefix, report_reference
    )


def parse_banner_hs_xlsx(xlsx_path: str) -> pd.DataFrame:
    return _parse(xlsx_path, "banner_hs_xlsx", "banner-master-hs-xlsx")


def parse_banner_hs_v1(xlsx_path: str) -> pd.DataFrame:
    return _parse(xlsx_path, "banner_hs_v1", "banner-master-hs-v1")
