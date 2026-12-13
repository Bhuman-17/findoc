"""Backward-compatible provider module alias."""
import sys
from app.data import sec_edgar as _implementation
sys.modules[__name__] = _implementation
