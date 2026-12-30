"""Strict loader and fail-closed adapter for versioned CAM machine profiles.

Loading preserves explicitly unknown values. Constructing a machine-bound NC
validator is stricter: units, all three travel envelopes and a feed ceiling
must be configured before validation can be treated as bounded.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from src.cam.estlcam_nc_validator import AxisLimit, EstlcamNCValidator


class MachineProfileError(ValueError):
    """Raised when a machine profile is malformed or incomplete for use."""


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise MachineProfileError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise MachineProfileError(f"non-standard JSON numeric constant: {value}")


def load_machine_profile(path: str | Path, schema_path: str | Path) -> dict[str, Any]:
    """Load and structurally/semantically validate a profile without guessing."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
        schema_raw = Path(schema_path).read_text(encoding="utf-8")
        profile = json.loads(
            raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant
        )
        schema = json.loads(
            schema_raw, object_pairs_hook=_unique_object, parse_constant=_reject_constant
        )
    except MachineProfileError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise MachineProfileError(f"cannot read machine profile/schema: {exc}") from exc

    try:
        Draft202012Validator.check_schema(schema)
        errors = sorted(
            Draft202012Validator(schema).iter_errors(profile),
            key=lambda error: list(error.absolute_path),
        )
    except Exception as exc:
        raise MachineProfileError(f"invalid profile schema: {exc}") from exc
    if errors:
        first = errors[0]
        location = ".".join(str(part) for part in first.absolute_path) or "<root>"
        raise MachineProfileError(f"profile schema error at {location}: {first.message}")

    units = profile["units"]
    if (units["linear"], units["feed"]) not in (
        ("mm", "mm/min"), ("inch", "inch/min"), (None, None)
    ):
        raise MachineProfileError("linear and feed units must both be configured and match, or both be null")

    for axis, limits in profile["travel"].items():
        minimum, maximum = limits["minimum"], limits["maximum"]
        if minimum is not None and maximum is not None:
            if (isinstance(minimum, bool) or isinstance(maximum, bool)
                    or not math.isfinite(minimum) or not math.isfinite(maximum)
                    or minimum >= maximum):
                raise MachineProfileError(f"invalid finite ordered travel range for {axis}")

    feed = profile["maximum_feed"]
    if feed is not None and (
        isinstance(feed, bool) or not math.isfinite(feed) or feed <= 0
    ):
        raise MachineProfileError("maximum_feed must be finite and positive or null")
    return profile


def build_profile_validator(profile: dict[str, Any]) -> EstlcamNCValidator:
    """Build a bounded validator only when all required physical limits are set."""
    units = profile["units"]
    linear_unit, feed_unit = units["linear"], units["feed"]
    if (linear_unit, feed_unit) not in (("mm", "mm/min"), ("inch", "inch/min")):
        raise MachineProfileError("cannot validate machine-bound NC: units are not configured")

    limits: dict[str, AxisLimit] = {}
    for axis in ("X", "Y", "Z"):
        values = profile["travel"][axis]
        minimum, maximum = values["minimum"], values["maximum"]
        if minimum is None or maximum is None:
            raise MachineProfileError(f"cannot validate machine-bound NC: {axis} travel is not configured")
        limits[axis] = AxisLimit(minimum, maximum)

    maximum_feed = profile["maximum_feed"]
    if maximum_feed is None:
        raise MachineProfileError("cannot validate machine-bound NC: maximum feed is not configured")
    if profile["spindle"]["output_enabled"] is not False:
        raise MachineProfileError("spindle output must remain disabled in this draft profile")

    return EstlcamNCValidator(
        expected_unit=linear_unit,
        axis_limits=limits,
        maximum_feed=maximum_feed,
        allow_arcs=False,
        allow_spindle_words=False,
        require_unit_declaration=True,
        require_coordinate_mode=True,
    )
