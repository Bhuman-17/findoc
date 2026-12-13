"""Compatibility alias; implementation lives in app.data.market_data."""
import sys
from app.data import market_data as _implementation
sys.modules[__name__] = _implementation
