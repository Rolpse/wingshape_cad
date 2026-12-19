"""Explicit, conservative length-unit conversion for CAM inputs.

This utility does not infer a unit from an NC file. Callers must provide both
source and target units from trusted configuration or operator input.
"""
from __future__ import annotations

import math
from typing import Final

_MM_PER_INCH: Final[float] = 25.4
_UNITS = frozenset({"mm", "inch"})


class UnitConversionError(ValueError):
    """Raised when a length cannot be converted without guessing."""


def convert_length(value: int | float, *, source_unit: str,
                   target_unit: str) -> float:
    """Convert a finite length between mm and inch; reject ambiguous inputs.

    Booleans are deliberately rejected although Python treats them as integers.
    The returned value must remain finite and non-zero inputs must not silently
    underflow to zero.
    """
    if (not isinstance(source_unit, str) or not isinstance(target_unit, str)
            or source_unit not in _UNITS or target_unit not in _UNITS):
        raise UnitConversionError("source_unit and target_unit must be 'mm' or 'inch'")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise UnitConversionError("length must be a numeric value, not bool or text")
    try:
        numeric = float(value)
    except (OverflowError, ValueError) as exc:
        raise UnitConversionError("length is outside floating-point range") from exc
    if not math.isfinite(numeric):
        raise UnitConversionError("length must be finite")
    if source_unit == target_unit:
        result = numeric
    elif source_unit == "inch":
        result = numeric * _MM_PER_INCH
    else:
        result = numeric / _MM_PER_INCH
    if not math.isfinite(result):
        raise UnitConversionError("converted length overflows floating-point range")
    if numeric != 0.0 and result == 0.0:
        raise UnitConversionError("converted non-zero length underflows to zero")
    return result
