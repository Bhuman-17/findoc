"""Backward-compatible provider module alias."""
import sys
from app.data import simfin_data as _implementation
sys.modules[__name__] = _implementation
