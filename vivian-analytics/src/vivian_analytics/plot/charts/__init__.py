"""Import every chart module here so decorating registers it."""

from . import example_charts, icpms_quant  # noqa: F401

__all__ = ["example_charts", "icpms_quant"]
