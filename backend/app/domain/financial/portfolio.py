"""Backward-compatible module alias; implementation lives in app.finance.portfolio."""
import sys
from app.finance import portfolio as _implementation
sys.modules[__name__] = _implementation
