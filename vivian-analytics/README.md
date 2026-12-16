# vivian-analytics

Excel workbooks in, analysis-ready charts out. The project is currently in its
real-data reconnaissance phase: the configured scrape inventories every file
under `data/Cations-selected` without yet assigning scientific meaning to the
worksheets.

```
 .xlsx ──▶ [1] scrape ──▶ TableSet ──▶ [2] analyze ──▶ TableSet ──▶ [3] plot ──▶ .png/.svg
             (complex)      (tidy)        (simple math)   (+derived)   (simple)
                  │                            │                          │
             data/interim               data/processed              data/figures
```

## The three stages

| Stage | Input | Output | Rule it lives by |
|---|---|---|---|
| `scrape` | `.xlsx` | tidy `Table`s | knows spreadsheets, knows **no** math and **no** charts |
| `analyze` | `TableSet` | `TableSet` + derived columns/summaries | pure pandas, never opens a file, never draws |
| `plot` | `TableSet` | figures | draws only; if a number isn't a column, it belongs upstream |

The only thing all three share is [contracts.py](src/vivian_analytics/contracts.py).
No stage imports another stage — `pipeline.py` is the single module that knows
about all three. That means you can `import vivian_analytics.analyze` and run it
against hand-built DataFrames with no Excel and no matplotlib anywhere in sight.

Each hand-off is also persisted to disk (parquet + `manifest.json`), so after
tweaking a chart you run `vivian plot` and never re-parse a workbook.

## Layout

```
src/vivian_analytics/
  contracts.py          Table, TableSet, Provenance — the shared vocabulary
  config.py             one YAML -> ScrapeConfig / AnalyzeConfig / PlotConfig
  store.py              TableSet <-> parquet + manifest, the stage hand-off
  pipeline.py           the only module that touches all three stages
  cli.py                vivian scrape | analyze | plot | run | list

  scrape/               [1] the complex, workbook-specific stage
    workbook.py           openpyxl wrapper; raw + merged-cell-filled grids
    locate.py             find anchors, header rows, and blocks by content
    clean.py              Excel text -> typed columns; drop spacers and totals
    base.py               Extractor ABC + registry
    extractors/           ONE MODULE PER WORKBOOK SHAPE  <- most new code goes here

  analyze/              [2] the simple, pure stage
    base.py               Analysis ABC + registry (requires / produces)
    steps/                one module per family of calculations

  plot/                 [3] the simple, drawing-only stage
    theme.py              validated palette, light + dark, matplotlib rcParams
    marks.py              shared mark helpers (bars, lines, legends, axes)
    base.py               Chart ABC + registry
    charts/               one module per family of figures
```

## Current usage

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"

.venv/bin/vivian list          # registered extractors, analyses, and charts
.venv/bin/vivian scrape        # profile all data/Cations-selected/*.xlsx
```

Configuration is [config/default.yaml](config/default.yaml); each stage reads
only its own block. The current scrape writes four concatenated parquet tables
and a manifest to `data/interim`:

- `workbook_profile`: one row per source file;
- `sheet_profile`: dimensions, scanned bounds, cell counts, and shape class;
- `header_profile`: likely header rows with full column-label maps;
- `row_block_profile`: contiguous occupied row ranges.

The scan is deliberately bounded (5,000 rows and 500 columns by default) and
records truncation. This avoids a common Excel failure mode where formatting
alone makes a short sheet claim it has more than a million rows.

The invented Q3 example remains as a test fixture. It can be regenerated with
`.venv/bin/python tools/make_sample_workbook.py data/raw/sample_q3.xlsx`, but it
is no longer the configured production input.

## Adding things

**A new workbook shape** — copy
[scrape/extractors/example_sheet.py](src/vivian_analytics/scrape/extractors/example_sheet.py),
change `sheet_pattern` / `anchor` / the reshape, add it to
`scrape/extractors/__init__.py`. Anchor on *visible text*, not cell addresses:
sheets drift a row every year. Emit tidy long-form data and let `analyze` do
the arithmetic — never carry a workbook's own `Total` row through.

**A new calculation** — copy a class in
[analyze/steps/example_metrics.py](src/vivian_analytics/analyze/steps/example_metrics.py).
Declare `requires` / `produces`; state the formula in the docstring. Steps whose
inputs are missing are skipped with a warning, so a partial scrape still yields
partial analysis.

**A new figure** — copy a class in
[plot/charts/example_charts.py](src/vivian_analytics/plot/charts/example_charts.py).
Use the helpers in `plot/marks.py` so every chart obeys the same rules:
categorical colors assigned in fixed slot order and never cycled, one y-axis per
chart (never dual-axis), a legend whenever there are two or more series, direct
labels rather than a number on every point.

## Provenance

Every `Table` carries a `Provenance` record — source file, sheet, cell range,
producing extractor, and (after analysis) its parent tables. A number in a chart
can always be traced back to the cell it came from:

```python
from vivian_analytics import store
tables = store.load("data/processed")
print(tables["region_summary"].provenance)
```

## Tests

```bash
.venv/bin/pytest        # scrape against a generated fixture workbook,
                        # analyze against hand-built DataFrames,
                        # plot rendered to a tmpdir
.venv/bin/ruff check src tests tools
```
