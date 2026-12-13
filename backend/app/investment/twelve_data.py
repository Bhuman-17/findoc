"""Compatibility alias; canonical provider lives in app.data.twelve_data."""
import sys
from app.data import twelve_data as _implementation
sys.modules[__name__] = _implementation
