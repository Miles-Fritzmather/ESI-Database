"""Watersheds database: extractor specs, input-file -> extractor mapping, and the
authoritative site-name registry workbook.

Every file dropped into ``inputs/Watersheds/`` should have an entry in :data:`FILE_MAP`
pointing at the extractor that scrapes it into the Watersheds database.

Each extractor module leads with the sheet it reads and the column map:

- ``sample`` / ``field`` columns are copied onto every output row
- ``analyte`` / ``derived`` columns are melted into one lab_results row each
- ``ignore`` / ``drop`` columns are not scraped

Special cases (which rows are kept, how coordinates are parsed, site-code
overrides, analytes stored under a name that is not the header) are the next
block in that file. Which canonical field lands in which SQL table is
``columns.py``.
"""

from sql_injector import ExtractorSpec  # type: ignore[import-not-found]
import site_registry  # type: ignore[import-not-found]

from . import (
    ac_water_quality_extractor,
    banner_hs_extractor,
    boggy_creek_extractor,
    christian_supp_extractor,
    joslyn_extractor,
    libbing_extractor,
    lucy_extractor,
    master_extractor,
    mirasol_extractor,
    waller_results_extractor,
)


EXTRACTORS = {
    "boggy-creek": ExtractorSpec(
        key="boggy-creek",
        name="Boggy Creek",
        parse_excel=boggy_creek_extractor.parse_all_sheet,
    ),
    "master": ExtractorSpec(
        key="master",
        name="Urban Watershed Master",
        parse_excel=master_extractor.parse_master_sheet,
    ),
    "christian-supp": ExtractorSpec(
        key="christian-supp",
        name="Christian Supp (Geochemical Data)",
        parse_excel=christian_supp_extractor.parse_geochemical_sheet,
    ),
    "banner-hs-xlsx": ExtractorSpec(
        key="banner-hs-xlsx",
        name="Banner Master HS (.xlsx)",
        parse_excel=banner_hs_extractor.parse_banner_hs_xlsx,
    ),
    "banner-hs-v1": ExtractorSpec(
        key="banner-hs-v1",
        name="Banner Master HS (version 1)",
        parse_excel=banner_hs_extractor.parse_banner_hs_v1,
    ),
    "mirasol": ExtractorSpec(
        key="mirasol",
        name="Mirasol Springs (Water Samples)",
        parse_excel=mirasol_extractor.parse_water_samples,
    ),
    "libbing": ExtractorSpec(
        key="libbing",
        name="Libbing Master (Charge Balance)",
        parse_excel=libbing_extractor.parse_charge_balance_sheet,
    ),
    "waller-results": ExtractorSpec(
        key="waller-results",
        name="Waller Creek Results (All)",
        parse_excel=waller_results_extractor.parse_all_sheet,
    ),
    "ac-water-quality": ExtractorSpec(
        key="ac-water-quality",
        name="Austin Community Water Quality (All Results)",
        parse_excel=ac_water_quality_extractor.parse_all_results_sheet,
    ),
    "joslyn-reu2024": ExtractorSpec(
        key="joslyn-reu2024",
        name="REU 2024 HS Data Summary (Joslyn)",
        parse_excel=joslyn_extractor.parse_reu2024_summary,
    ),
    "lucy-reu2024": ExtractorSpec(
        key="lucy-reu2024",
        name="REU 2024 HS Data Summary (Lucy transect)",
        parse_excel=lucy_extractor.parse_lucy_summary,
    ),
}


# Input filename (as it appears in inputs/Watersheds/) -> extractor key.
FILE_MAP = {
    "MasterData_Urban Watershed_02.14.23 (V3).xlsx": "master",
    "Boggy Creek Database_Pagan.xlsx": "boggy-creek",
    "Christian Supp Data.xlsx": "christian-supp",
    "Banner_Master_110524HS.xlsx": "banner-hs-xlsx",
    "Banner_Master_110524HS (version 1).xlsb.xlsx": "banner-hs-v1",
    "Mirasol Springs Master Spreadsheet.xlsx": "mirasol",
    "Libbing Master Data 05.13.26.xlsx": "libbing",
    "Results_Water quality_Waller.xlsx": "waller-results",
    "Results water quality AC.xlsx": "ac-water-quality",
    # The REU 2024 workbook is scraped for its 'Lucy' transect sheet. Its other sheet
    # ('Joslyn': ONCK/BLCK/WAL sites) is left unmapped for now (joslyn-reu2024 extractor kept
    # in EXTRACTORS for when its site identities are settled).
    "REU2024_DataSummary_HSclean.xlsx": "lucy-reu2024",
}


# Extractor keys recognized but excluded from the main injection (kept in code):
#   ac-water-quality - Austin Community household study; kept ONLY as a standalone, isolated
#                      ac_water_quality table (see EXTRA_BUILDERS), never in the site schema.
#   joslyn-reu2024   - the REU 'Joslyn' sheet (ONCK/BLCK/WAL); unmapped, site identities TBD.
# Mirasol and the REU 'Lucy' transect ARE now injected (see EXTRA_BUILDERS / FILE_MAP).
EXCLUDED_KEYS = frozenset({"ac-water-quality", "joslyn-reu2024"})


# Extra build steps run (conn, input_dir) after the registry is seeded and before injection.
# These handle data that does not fit the standard registry-then-inject flow:
#   * seed_mirasol_sites       - pre-seed Mirasol's non-registry Site Codes as hill-country
#                                sites so injected Mirasol rows resolve onto them by code.
#   * seed_lucy_transect_sites - create the BOG-7.1..8.2 transect sub-sites (BOG-8 exists) with
#                                the field IDs (BC 500, ...) as aliases + notes, so both the
#                                Lucy sheet and the Boggy Pagan rows resolve onto them.
#   * build_ac_side_table      - dump the AC study into a standalone isolated table.
EXTRA_BUILDERS = (
    mirasol_extractor.seed_mirasol_sites,
    lucy_extractor.seed_lucy_transect_sites,
    ac_water_quality_extractor.build_ac_side_table,
)


# Authoritative site-name registry seeded into the Watersheds database before injection.
REGISTRY_PATH = site_registry.WATERSHEDS_REGISTRY_PATH
