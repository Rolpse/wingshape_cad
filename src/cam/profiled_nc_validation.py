"""Fail-closed construction of an NC validator from a machine profile.

A profile with unknown units, travel limits, or feed ceiling can be loaded for
inspection, but cannot be used to construct a machine-bounded validator.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from .estlcam_nc_validator import AxisLimit, EstlcamNCValidator
from .machine_profile import (
    DEFAULT_SCHEMA,
    MachineProfileError,
    load_machine_profile,
    validate_machine_profile,
)


def build_validator_from_profile(
    profile: Mapping[str, Any],
) -> EstlcamNCValidator:
    """Build a bounded validator only when all required limits are measured.

    This does not authorize machine operation. Spindle words remain disabled.
    """
    if not isinstance(profile, dict):
        raise MachineProfileError("machine profile must be an object")
    validate_machine_profile(profile)

    unit = profile["units"]
    if unit not in ("mm", "inch"):
        raise MachineProfileError("units are not configured; NC validation is blocked")

    raw_limits = profile["travel_limits"]
    if any(raw_limits[axis] is None for axis in ("X", "Y", "Z")):
        raise MachineProfileError("complete measured XYZ travel limits are required")

    maximum_feed = profile["maximum_feed"]
    if maximum_feed is None:
        raise MachineProfileError("maximum_feed is not configured; NC validation is blocked")

    limits = {
        axis: AxisLimit(
            minimum=raw_limits[axis]["minimum"],
            maximum=raw_limits[axis]["maximum"],
        )
        for axis in ("X", "Y", "Z")
    }
    return EstlcamNCValidator(
        expected_unit=unit,
        axis_limits=limits,
        maximum_feed=maximum_feed,
        allow_arcs=False,
        allow_spindle_words=False,
        require_full_position=True,
    )


def load_validator_from_profile(
    profile_path: str | Path,
    *,
    schema_path: str | Path = DEFAULT_SCHEMA,
) -> EstlcamNCValidator:
    """Load a profile from disk and fail closed if it cannot bound NC checks.

    Unknown machine measurements are preserved by the loader and cause
    validator construction to fail; no defaults are inferred.
    """
    profile = load_machine_profile(profile_path, schema_path=schema_path)
    return build_validator_from_profile(profile)
