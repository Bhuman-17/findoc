"""Compatibility alias; implementation lives in app.data.nse_filings."""
import sys
from app.data import nse_filings as _implementation
sys.modules[__name__] = _implementation
