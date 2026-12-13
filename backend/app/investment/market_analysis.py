"""Compatibility alias; implementation lives in app.finance.market_analysis."""
import sys
from app.finance import market_analysis as _implementation
sys.modules[__name__] = _implementation
