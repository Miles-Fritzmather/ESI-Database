"""Import every extractor module here so decorating registers it.

One module per workbook shape. Keep them small and independently testable.
"""

from . import example_sheet, icpms_quant, structure_profile  # noqa: F401

__all__ = ["example_sheet", "icpms_quant", "structure_profile"]
