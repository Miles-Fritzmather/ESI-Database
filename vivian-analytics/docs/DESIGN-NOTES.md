# vivian-analytics — design notes and open concerns

Status: skeleton complete; real-workbook structure scrape implemented. 2026-08-31.

## 0. Real-workbook reconnaissance update

`data/Cations-selected` is now the configured source. A bounded
`structure_profile` extractor successfully scans all 26 workbooks and emits
four batch tables: workbook inventory, sheet inventory, likely header rows, and
contiguous occupied row blocks. Matching tables from multiple workbooks are now
concatenated under a stable name with an explicit `source_file` column, which
resolves the asymmetric first-file naming problem described in the original
§4.2 for same-shape outputs.

The first run found 127 worksheets and about 1.54 million non-empty cells. The
corpus is not one uniform layout. It contains at least three broad families:

1. sectioned raw ICP-MS exports, generally 180–246 columns wide, with repeated
   calibration/blank/sample headers;
2. curated `For_spreadsheet`, `Summary`, `Samples`, rock, soil, and evaporite
   tables with one principal header row;
3. dilution and sample-ID lookup sheets, generally much narrower.

One `Dilutions` tab declares `A1:N1032274` even though content found by the
bounded scan ends at row 82. The profiler reports this truncation rather than
materializing a million-row grid. This confirms that bounded access is a
load-bearing requirement for the real files.

This pass is intentionally structural. It does not yet choose which tabs are
authoritative, reconcile overlapping summary workbooks, interpret filtration
or dilution fields, choose preferred analyte channels, or normalize units.

---

## 1. What was built

A three-stage pipeline with a bounded real-workbook profiler, roughly 2,350
lines of source, plus tests and tooling.

```
.xlsx ──▶ [1] scrape ──▶ TableSet ──▶ [2] analyze ──▶ TableSet ──▶ [3] plot ──▶ .png
             (complex)      (tidy)       (simple math)  (+derived)   (simple)
                  │                            │                         │
             data/interim                data/processed            data/figures
```

| Area | State |
|---|---|
| Stage 1 `scrape` | Machinery complete; structural extractor runs across all real workbooks; semantic extractors still pending |
| Stage 2 `analyze` | Machinery complete; four **template** calculations |
| Stage 3 `plot` | Machinery complete; four **template** charts, validated palette |
| Hand-off / persistence | Complete — parquet + `manifest.json`, round-trip tested |
| CLI | Complete — `scrape` / `analyze` / `plot` / `run` / `list` |
| Tests | 21 passing; scrape against generated fixtures, multi-workbook profiling, analyze against hand-built DataFrames, plot rendered to a tmpdir |
| Lint | `ruff` clean |
| Environment | `.venv` on Python 3.13, project installed editable with dev extras |

### Verification actually performed

- `vivian run` end to end: 1 workbook → 1 table → 4 analyses → 4 figures.
- Stage independence proved by import, not by inspection: importing any one of
  `scrape` / `analyze` / `plot` pulls in **zero** modules from the other two.
- Figures were **rendered and looked at**, not just saved. That caught three
  layout bugs that all tests passed through happily:
  1. end-of-line direct labels clipped at the figure edge;
  2. day-resolution date ticks on monthly data;
  3. stacked bars collapsing to hairlines — bar width `0.62` was being
     interpreted as 0.62 *days* on a datetime axis.
- One real logic bug found and fixed in `locate`: blank-row detection read
  `NaN` cells as the string `"nan"`, which is truthy, so blocks never
  terminated and swept up the sheet's own `Total` row.
- The categorical palette was run through a colorblind-separation validator
  (passes; see §3.9 for the caveat it raised).

---

## 2. The load-bearing design decision

**All coupling between stages goes through `contracts.py`, and nothing else.**

Every other decision below is downstream of this one. `scrape` never imports
`analyze`; `analyze` never imports `plot`; none of them import each other in
either direction. `pipeline.py` is the single module that knows all three exist.

The practical payoff: `analyze` can be exercised against hand-built DataFrames
with no Excel file and no matplotlib import anywhere in the process — which is
exactly what `tests/test_analyze.py` does. When the real workbooks arrive and
the scraper needs rewriting three times, the calculations and charts do not move.

The rule that keeps the boundary from eroding under maintenance pressure:

| Stage | Knows about | Must never |
|---|---|---|
| `scrape` | openpyxl, merged cells, footnotes, accounting negatives | do arithmetic, draw |
| `analyze` | pandas | open a file, draw |
| `plot` | matplotlib | compute anything |

The third row is the one that will be tempting to break. "Just sum it in the
chart" is how a plotting module becomes a second, undocumented analysis layer.
If a chart needs a number that is not already a column, the number belongs
upstream.

---

## 3. Design decisions, with rationale

### 3.1 `TableSet` of `Table`, not a bare `dict[str, DataFrame]`

A raw DataFrame loses everything the later stages want: what unit a column is
in, what to call it on an axis, and where the number came from. `Table` carries
`df` + `units` + `labels` + `provenance`; `TableSet` is an ordered, name-keyed
`Mapping` of them. The cost is one indirection (`tables["x"].df`); the benefit
is that `ax.set_ylabel(table.label("value"))` renders "Reported value (units)"
without the chart hardcoding a string the scraper already knew.

### 3.2 Provenance as a first-class field

Every `Table` records source file, sheet, cell range, producing extractor, and
(after analysis) its parent tables. A number in a chart can be traced back to
the cell it came from. For a tool whose output is going into further analysis by
people who did not run it, "where did 4,589 come from" is the question that gets
asked, and answering it from the artifact beats answering it from memory.

### 3.3 Decorator registries per stage

Adding a workbook shape, a calculation, or a figure is a one-file change plus
one import line. The alternative — dotted class paths in YAML — buys plugin-style
late binding this project does not need, at the cost of typo-driven runtime
failures. `vivian list` prints what is registered.

### 3.4 Disk hand-off between every stage

Each stage writes parquet + a JSON manifest. This is what turns "the stages are
decoupled" from an architecture-diagram claim into a workflow property: after
tweaking a chart you run `vivian plot`, which reads `data/processed` and never
re-parses a workbook. Given that scraping is the slow, brittle stage and
plotting is the one that gets iterated on twenty times in an afternoon, this is
the ergonomics decision that matters most day to day.

### 3.5 Anchor-based location, not cell addresses

`locate.py` finds blocks by *visible text* — "find the cell that says `Region`,
read the rectangle under it until a blank row." Hardcoded `B7:M42` is correct
until someone inserts a row, and then it is silently wrong, which is worse than
loudly broken. The template extractor demonstrates the pattern; new extractors
should follow it.

### 3.6 Scrape emits tidy long form and drops the workbook's own totals

`clean.drop_total_rows` deliberately discards inherited `Total` rows. Totals are
recomputed in `analyze`. Carrying a spreadsheet's totals through means a
double-count the first time someone groups by region, and it means the pipeline
silently inherits whatever was wrong with the original formula.

### 3.7 Skip-don't-fail, with a strict escape hatch

A failing extractor is logged and skipped so one bad sheet does not kill a batch
(`strict: true` in config inverts this). An analysis step or chart whose required
tables are absent is skipped with a warning. A partial scrape therefore still
yields partial analysis and partial figures. The risk is a silently thin output;
the mitigation is that every skip is logged with the specific missing table name.

### 3.8 Class-based extractors, `requires`/`produces` on analyses

Extractors are classes because they carry per-run options and a two-phase
protocol (`applies_to` is a cheap check, `extract` is the expensive one).
Analyses declare `requires` and `produces` as tuples — currently used for
skip-logic and documentation, and ready for topological sorting later (§4.4).

### 3.9 Theme as data; fixed categorical slots that raise rather than cycle

`theme.py` holds validated light and dark palettes and installs them into
matplotlib `rcParams`. `Theme.series_color(i)` raises past the eighth slot
rather than wrapping around, because a cycled palette means two different
entities wearing the same color in the same chart — a wrong chart that looks
fine. Past eight series the answer is "Other" or small multiples.

Charts get `marks.py` helpers so the drawing rules are enforced in one place:
one y-axis only (never dual-axis), a legend whenever there are ≥2 series,
selective direct labels rather than a number on every point, a 2px surface gap
between stacked fills.

**Caveat from the palette validation:** three light-mode slots (aqua, yellow,
magenta) sit below 3:1 contrast against the light surface. That is legal only
with visible direct labels or a table view. `marks.bars` labels values directly
and `marks.line_series` labels line ends, so the current charts comply — but
this is enforced by convention, not by an assertion. A new chart that omits
labels would quietly violate it.

### 3.10 Headless by default

`plot/__init__.py` sets the `Agg` backend at import. The pipeline is a batch
tool; a notebook can override before importing.

---

## 4. Concerns and open questions

Ordered roughly by how much they should worry us.

### 4.1 Semantic extraction is still undecided (highest risk)

The original analysis and charts are still written against an **invented**
sheet layout (`Region | Jan | Feb | Mar | Notes`) produced by
`tools/make_sample_workbook.py`. They remain useful test fixtures, but nothing
about their scientific meaning matches the real workbooks.

The structural scan now gives us the real shapes. The next decision is which
family should become the first semantic source: the curated summary tabs or the
raw sectioned ICP-MS results. That choice determines how dilution factors,
replicates, filters, detection limits, and duplicate analyte channels should be
handled.

### 4.2 Multi-workbook concatenation is implemented for matching shapes

`scrape.run` now concatenates tables when the producer, columns, units, and
labels match. Every emitted scrape table includes `source_file`, and batch
provenance lists every source workbook. This gives downstream analysis one
stable table name rather than silently binding only to the first file.

Different schemas still remain separate. Once semantic extractors exist, we
should verify that nominally matching sheets really share units and grain
before relying on schema equality as the concatenation rule.

### 4.3 `SOURCE` as a hardcoded constant is the soft spot in the independence claim

`analyze/steps/example_metrics.py` and `plot/charts/example_charts.py` each
hardcode the table name they read. The stages do not import each other, but they
do agree on a magic string, and nothing checks that agreement until runtime.
It is the right amount of coupling for four steps; at forty it will be a
maintenance problem. Options when it gets there: declare table names in config
and inject them, or introduce a small named-dataset layer that both sides
resolve through.

### 4.4 Analysis ordering is manual

Steps run in the order listed in config, with skip-if-inputs-missing. The
`requires`/`produces` metadata needed for a topological sort is already
recorded but not used. Fine now; worth wiring up once there are enough steps
that hand-ordering them becomes a source of bugs. The failure mode today is
benign (a step is skipped and says so), not silent.

### 4.5 `data_only=True` returns *cached* formula values

If a workbook contains formulas and has never been opened and recalculated by
Excel, openpyxl returns `None` for those cells — not an error, just missing
data. If the real workbooks are generated programmatically or by an export that
does not populate the formula cache, this will look like a scraper bug and will
not be one. Worth checking against a real file early. Mitigation if it bites:
detect an all-`None` numeric block and fail loudly rather than emitting an
empty table.

### 4.6 Whole-workbook load into memory

`read_only=False` is required for merged-cell ranges, which the scraper depends
on. It also means the full workbook is materialized. Fine for typical reporting
spreadsheets; a problem for very large files. Not worth solving until it is
actually a problem, but it is a known ceiling rather than an unknown one.

### 4.7 Format coverage

`.xlsx` and `.xlsm` only. No legacy `.xls`, no CSV. If either shows up, `.xls`
needs `xlrd` and a separate code path (no merged-cell API parity); CSV would
bypass most of the `scrape` machinery and should probably be its own trivial
extractor rather than a special case inside the existing one.

### 4.8 Type stability across the parquet boundary

Object columns with genuinely mixed types will fail on write. `clean.coerce`
exists to prevent this by giving each column a declared kind, but an extractor
that skips coercion can produce a table that scrapes fine and fails on save.
A schema check at `emit` time would close this; not yet implemented.

### 4.9 No CI, no type checking

`pytest` and `ruff` run locally and pass. There is no CI workflow and no `mypy`
configuration. The codebase is annotated throughout, so adding `mypy` should be
cheap — worth doing before the extractor count grows, since the registries are
the kind of dynamic dispatch that benefits most from static checking.

### 4.10 Small trap in the template extractor

`_to_long` hardcodes the year: `long["period"] + " 2026"`. It is template code
and will be replaced, but it is exactly the sort of line that gets copied into a
real extractor and forgotten. Flagging it explicitly so it does not survive by
accident.

---

## 5. Suggested next steps

1. Choose the first authoritative data family: curated result tabs or raw
   sectioned instrument exports.
2. Define the minimum normalized record: sample/site/date, matrix or sample
   type, filtration state, dilution, analyte/channel, value, unit, and flags.
3. Implement the first semantic extractor using the structural signatures and
   anchor-based location; keep the profiler as a regression/triage tool.
4. Decide how to reconcile the cumulative summary/rock workbooks with their
   apparent source workbooks so records are not double-counted.
5. Then, in rough order of value: `mypy` + CI, schema validation at `emit`,
   topological ordering for analyses.
