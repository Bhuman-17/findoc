"""Backward-compatible provider module alias."""
import sys
from app.data import twelve_data as _implementation
sys.modules[__name__] = _implementation
