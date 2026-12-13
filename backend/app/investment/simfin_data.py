"""Compatibility alias; canonical provider lives in app.data.simfin_data."""
import sys
from app.data import simfin_data as _implementation
sys.modules[__name__] = _implementation
