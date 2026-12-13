"""Compatibility alias; implementation lives in app.data.public_history."""
import sys
from app.data import public_history as _implementation
sys.modules[__name__] = _implementation
