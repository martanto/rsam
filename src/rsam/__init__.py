"""Expose the RSAM processor and installed package metadata."""

from importlib.metadata import version

from rsam.rsam import RSAM
from rsam.plot.plot_rsam import PlotRsam


__version__ = version("rsam")
__author__ = "Martanto"
__author_email__ = "martanto@live.com"
__license__ = "MIT"
__copyright__ = "Copyright (c) 2026, Martanto"
__url__ = "https://github.com/martanto/rsam"

__all__ = [
    "RSAM",
    "PlotRsam",
]
