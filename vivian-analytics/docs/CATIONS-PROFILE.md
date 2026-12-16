# Cations workbook profile

Generated from the first bounded structure scrape of
`data/Cations-selected/*.xlsx` on 2026-08-31.

## Corpus

- 26 workbooks
- 127 worksheets
- approximately 1.54 million non-empty cells scanned
- approximately 141,000 formula cells and 500 stored Excel error cells
- worksheet widths from 3 to 246 columns in the operational files
- no exact whole-file duplicates by SHA-256, although several rock/soil files
  contain repeated copies or revisions of the same source tabs

The complete machine-readable inventories are the profile parquet files and
`manifest.json` in `data/interim`.

## Broad workbook families

### Raw instrument exports

Most dated result workbooks contain one primary raw ICP-MS sheet. Common names
include `ICP-MS results`, `RawData`, `All results`, `Results`, numeric tabs such
as `1`, and site-specific result names. These are generally 180–246 columns
wide and split into many sections (calibration standards, blanks, references,
samples, and related QA/QC blocks). Header rows repeat within a sheet.

There are at least two instrument header generations:

- older labels such as `Folder:`, `Sample:`, `Misc Info:`, `Date:`, `Time:`,
  `ALS Vial:`, `Method:`, followed by labels such as `Li / 7 [#3]`;
- newer labels such as `DataFile`, `Acq.Date-Time`, `Type`, `SampleName`,
  `TotalDil.`, followed by labels such as `7->7Li[NG]`.

The exact analyte/channel columns change between runs. A semantic extractor
should parse analyte, mass, and gas/mode from the header instead of binding to a
fixed column count.

### Curated result tables

Many workbooks also contain compact tabs named variants of `For_spreadsheet`,
`Pasteintospreadsheet`, `Copy_for_mirasol`, `Mirasol_Cations`, `Summary`, or
`Sheet1`. These more often use one header row and already carry sample/site/date
metadata plus selected cation and trace-element results. They are likely the
fastest path to a first useful normalized dataset, but formulas and units need
to be checked before treating them as authoritative.

The cumulative `Cations summary Mirasol.xlsx` workbook and the rock/soil files
also contain curated `Samples`, `Summary rocks`, `Soil cations`, `Soils`, and
`Evaporites` tabs. Several of those workbooks embed copies of raw source tabs,
so naively scraping every result-looking sheet would double-count records.

### Dilution and sample identity tables

The narrower `Dilutions`, `User Dilutions`, `Sample IDs`, and similarly named
tabs carry the lookup information needed to interpret sample names and net
dilution factors. Names and layouts vary substantially, but several header
signatures recur across the rock/soil workbook family.

## Confirmed edge cases

- `3. Yale Mirasol cation 10-28-24 results.xlsx` / `Dilutions` declares
  `A1:N1032274`; actual scanned content ends at `A1:N82`. The profiler clips the
  scan at 5,000 rows and records the truncation.
- Formula cells are common. Semantic extraction needs cached-value checks,
  because `openpyxl` cannot calculate formulas.
- Stored spreadsheet errors occur in several curated/reformatted sheets and in
  the rock/soil family. They must become explicit quality flags rather than
  silently coerced numeric nulls.
- Sheet names alone are not a safe classifier (`Sheet1`, `1`, and `Results` can
  all be materially different). Header signatures are more useful.

## Recommended first semantic pass

Start with curated one-header result tables, normalize them to long form, and
retain raw identifiers and provenance. A provisional record should include:

`source_file`, `source_sheet`, `source_row`, `sample_id`, `site`,
`sample_date`, `sample_type`, `filtration`, `dilution_factor`, `analyte`,
`mass`, `instrument_mode`, `value`, `unit`, `formula_or_error_flag`.

Once that works, add a separate extractor for the repeated-section raw
instrument sheets and use it to validate or fill gaps in the curated data.
