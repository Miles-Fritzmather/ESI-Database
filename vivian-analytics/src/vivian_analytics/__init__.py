"""vivian-analytics — Excel workbooks in, analysis-ready charts out.

Three independent stages, wired together by `pipeline`:

    scrape   .xlsx        -> TableSet   (complex, workbook-specific)
    analyze  TableSet     -> TableSet   (pure pandas math)
    plot     TableSet     -> figures    (matplotlib, no math)

Each stage imports only `contracts` and its own submodules, so any one of them
can be used, tested, or replaced without the other two.
"""

from .contracts import PipelineError, Provenance, Table, TableSet

__version__ = "0.1.0"
__all__ = ["Table", "TableSet", "Provenance", "PipelineError", "__version__"]
