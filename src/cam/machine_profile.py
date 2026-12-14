"""Load and semantically validate versioned CAM machine profiles.

This module validates configuration data only. It never supplies defaults for
unmeasured machine properties and never authorizes machine operation.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SCHEMA = ROOT / "schemas/cam/machine-profile-1.0.0.schema.json"


class MachineProfileError(ValueError):
    """Raised when a machine profile is malformed or unsafe to consume."""


def validate_machine_profile(
    profile: dict[str, Any], *, schema_path: str | Path = DEFAULT_SCHEMA
) -> dict[str, Any]:
    """Validate schema and cross-field invariants; return the unchanged profile."""
    if not isinstance(profile, dict):
        raise MachineProfileError("machine profile must be a JSON object")

    try:
        schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
        validator = Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(profile), key=lambda error: list(error.path))
    except (OSError, json.JSONDecodeError, TypeError) as exc:
        raise MachineProfileError(f"cannot load machine profile schema: {exc}") from exc

    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.absolute_path) or "<root>"
        raise MachineProfileError(f"schema violation at {location}: {first.message}")

    limits = profile["travel_limits"]
    configured = [limits[axis] is not None for axis in ("X", "Y", "Z")]
    if any(configured) and not all(configured):
        raise MachineProfileError("travel limits must be configured for all XYZ axes or none")

    for axis in ("X", "Y", "Z"):
        limit = limits[axis]
        if limit is None:
            continue
        minimum, maximum = limit["minimum"], limit["maximum"]
        if not (math.isfinite(minimum) and math.isfinite(maximum) and minimum < maximum):
            raise MachineProfileError(f"{axis} travel limits must be finite and minimum < maximum")

    for field, value in (
        ("maximum_feed", profile["maximum_feed"]),
        ("spindle.maximum_rpm", profile["spindle"]["maximum_rpm"]),
    ):
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise MachineProfileError(f"{field} must be finite and greater than zero")

    steps = profile["calibration"]["steps_per_unit"]
    for axis in ("X", "Y", "Z"):
        value = steps[axis]
        if value is not None and (not math.isfinite(value) or value <= 0):
            raise MachineProfileError(f"calibration.steps_per_unit.{axis} must be finite and positive")

    return profile


def load_machine_profile(
    path: str | Path, *, schema_path: str | Path = DEFAULT_SCHEMA
) -> dict[str, Any]:
    """Read and validate a profile without filling any unknown values."""
    try:
        profile = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise MachineProfileError(f"cannot read machine profile: {exc}") from exc
    return validate_machine_profile(profile, schema_path=schema_path)
