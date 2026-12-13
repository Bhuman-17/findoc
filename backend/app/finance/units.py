"""v1.2 fix 4: how a report figure's unit is written in answers.

Indian reports print money in ₹ crore or ₹ lakh while FinDoc stores the exact rupee value. The label
is taken from the stored unit text, else the extraction scale, else the ratio between the stored rupee
value and the printed figure (1e7 = crore, 1e5 = lakh). Without that evidence the label stays plain ₹;
the scale is never guessed.
"""
from __future__ import annotations

import math
import re

_SCALES = {"crore": 1e7, "lakh": 1e5}


def _printed_number(display: str) -> float | None:
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", display or "")
    try:
        return float(m.group(0).replace(",", "")) if m else None
    except ValueError:
        return None


def inr_scale(unit: str, display: str = "", raw_value: float | None = None, scale: str | None = None) -> str | None:
    """'crore', 'lakh' or None for a rupee figure."""
    u = (unit or "").lower()
    if "crore" in u or re.search(r"\bcr\b", u):
        return "crore"
    if "lakh" in u or "lac" in u:
        return "lakh"
    s = (scale or "").lower()
    if s in _SCALES:
        return s
    printed = _printed_number(display)
    if raw_value and printed:
        for name, factor in _SCALES.items():
            if math.isclose(abs(float(raw_value)), abs(printed) * factor, rel_tol=0.005):
                return name
    return None


def with_unit(display: str, unit: str, raw_value: float | None = None, scale: str | None = None) -> str:
    """'258,027' + INR (stored 2.58e12) -> '258,027 (₹ crore)'; USD million stays '(USD million)'."""
    value, unit = str(display or ""), str(unit or "").strip()
    if not unit or unit.lower() in value.lower() or unit == "%" and value.endswith("%"):
        return value
    if re.search(r"\bINR\b|₹", unit, re.I):
        if "₹" in value:                                   # already formatted, e.g. '₹8,420.00 Cr'
            return value
        name = inr_scale(unit, value, raw_value, scale)
        return f"{value} (₹ {name})" if name else f"₹{value}"
    return f"{value} ({unit})"
