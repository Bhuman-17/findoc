"""Backward-compatible module alias; implementation lives in app.finance.context."""
import sys
from app.finance import context as _implementation
sys.modules[__name__] = _implementation
