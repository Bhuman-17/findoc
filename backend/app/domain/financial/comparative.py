"""Backward-compatible module alias; implementation lives in app.finance.comparative."""
import sys
from app.finance import comparative as _implementation
sys.modules[__name__] = _implementation
