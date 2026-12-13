"""Backward-compatible module alias; implementation lives in app.finance.resolver."""
import sys
from app.finance import resolver as _implementation
sys.modules[__name__] = _implementation
