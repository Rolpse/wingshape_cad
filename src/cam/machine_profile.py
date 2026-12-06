"""Versioned, fail-closed MOCNC machine-profile loading.

Null means unknown/unmeasured. This module never supplies inferred machine limits.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from pathlib import Path
from typing import Any


class MachineProfileError(ValueError):
    """Raised when a machine profile is malformed or unsafe to interpret."""


def _unique_json_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise MachineProfileError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str) -> None:
    raise MachineProfileError(f"non-standard JSON numeric constant: {value}")


def _keys(value: dict[str, Any], expected: set[str], where: str) -> None:
    if not isinstance(value, dict) or set(value) != expected:
        raise MachineProfileError(f"{where} must contain exactly: {', '.join(sorted(expected))}")


def _optional_number(value: Any, where: str, *, positive: bool = False) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MachineProfileError(f"{where} must be a number or null")
    try:
        number = float(value)
    except (OverflowError, ValueError) as exc:
        raise MachineProfileError(f"{where} is outside the supported numeric range") from exc
    if not math.isfinite(number) or (positive and number <= 0):
        raise MachineProfileError(f"{where} must be finite" + (" and > 0" if positive else ""))
    return number


@dataclass(frozen=True)
class AxisTravel:
    minimum: float | None
    maximum: float | None

    @property
    def configured(self) -> bool:
        return self.minimum is not None and self.maximum is not None


@dataclass(frozen=True)
class MachineProfile:
    machine_id: str
    linear_unit: str | None
    feed_unit: str | None
    travel: dict[str, AxisTravel]
    maximum_feed: float | None
    spindle_configured: bool
    maximum_rpm: float | None
    estlcam_version: str | None

    @property
    def envelope_configured(self) -> bool:
        return set(self.travel) == {"X", "Y", "Z"} and all(
            axis.configured and axis.minimum < axis.maximum for axis in self.travel.values()
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MachineProfile":
        _keys(data, {"schema_version", "machine_id", "description", "kinematics",
                     "controller", "units", "travel", "motion", "spindle", "safety"}, "profile")
        if data["schema_version"] != "1.0.0":
            raise MachineProfileError("unsupported machine profile schema_version")
        if not isinstance(data["machine_id"], str) or not data["machine_id"].strip():
            raise MachineProfileError("machine_id must be a non-empty string")
        if not isinstance(data["description"], str):
            raise MachineProfileError("description must be a string")
        _keys(data["kinematics"], {"axis_count", "axes", "rotary_axes"}, "kinematics")
        if data["kinematics"] != {"axis_count": 3, "axes": ["X", "Y", "Z"], "rotary_axes": False}:
            raise MachineProfileError("this profile loader supports exactly 3-axis XYZ without rotary axes")
        _keys(data["controller"], {"board", "firmware_mode", "estlcam_version"}, "controller")
        if data["controller"]["board"] != "Arduino UNO" or data["controller"]["firmware_mode"] != "Estlcam":
            raise MachineProfileError("controller does not match the declared MOCNC target")
        version = data["controller"]["estlcam_version"]
        if version is not None and (not isinstance(version, str) or not version.strip()):
            raise MachineProfileError("estlcam_version must be a non-empty string or null")
        _keys(data["units"], {"linear", "feed"}, "units")
        linear, feed = data["units"]["linear"], data["units"]["feed"]
        if linear not in (None, "mm", "inch") or feed not in (None, "mm/min", "inch/min"):
            raise MachineProfileError("unsupported or inconsistent unit declaration")
        expected_feed = {"mm": "mm/min", "inch": "inch/min"}.get(linear)
        if feed is not None and expected_feed is None:
            raise MachineProfileError("feed unit cannot be configured without a linear unit")
        if feed is not None and feed != expected_feed:
            raise MachineProfileError("feed unit must match the configured linear unit")
        _keys(data["travel"], {"X", "Y", "Z"}, "travel")
        travel: dict[str, AxisTravel] = {}
        for axis, limits in data["travel"].items():
            _keys(limits, {"minimum", "maximum"}, f"travel.{axis}")
            low = _optional_number(limits["minimum"], f"travel.{axis}.minimum")
            high = _optional_number(limits["maximum"], f"travel.{axis}.maximum")
            if (low is None) != (high is None) or (low is not None and low >= high):
                raise MachineProfileError(f"travel.{axis} requires both limits or neither, with minimum < maximum")
            travel[axis] = AxisTravel(low, high)
        _keys(data["motion"], {"rapid_supported", "linear_supported", "arc_supported", "maximum_feed"}, "motion")
        motion = data["motion"]
        if any(type(motion[k]) is not bool for k in ("rapid_supported", "linear_supported", "arc_supported")):
            raise MachineProfileError("motion capability flags must be booleans")
        if not motion["rapid_supported"] or not motion["linear_supported"] or motion["arc_supported"]:
            raise MachineProfileError("profile only permits G00/G01 and requires both")
        max_feed = _optional_number(motion["maximum_feed"], "motion.maximum_feed", positive=True)
        _keys(data["spindle"], {"configured", "maximum_rpm", "control_word_output_verified"}, "spindle")
        spindle = data["spindle"]
        if type(spindle["configured"]) is not bool or type(spindle["control_word_output_verified"]) is not bool:
            raise MachineProfileError("spindle flags must be booleans")
        rpm = _optional_number(spindle["maximum_rpm"], "spindle.maximum_rpm", positive=True)
        if not spindle["configured"] and (rpm is not None or spindle["control_word_output_verified"]):
            raise MachineProfileError("unconfigured spindle cannot declare RPM or verified output")
        _keys(data["safety"], {"machine_calibration_verified", "work_zero_procedure_verified", "operator_release_required"}, "safety")
        safety = data["safety"]
        if any(type(safety[k]) is not bool for k in safety):
            raise MachineProfileError("safety flags must be booleans")
        if not safety["operator_release_required"]:
            raise MachineProfileError("operator release must remain required")
        return cls(data["machine_id"], linear, feed, travel, max_feed,
                   spindle["configured"], rpm, version)

    def build_validator(self):
        """Create a static validator using only explicitly configured profile values."""
        from src.cam.estlcam_nc_validator import AxisLimit, EstlcamNCValidator

        limits = {
            axis: AxisLimit(value.minimum, value.maximum)
            for axis, value in self.travel.items() if value.configured
        }
        return EstlcamNCValidator(
            expected_unit=self.linear_unit,
            axis_limits=limits,
            maximum_feed=self.maximum_feed,
            allow_arcs=False,
            # S words stay disabled until the NC validator also enforces a verified RPM ceiling.
            allow_spindle_words=False,
        )

    @classmethod
    def load(cls, path: str | Path) -> "MachineProfile":
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_unique_json_object, parse_constant=_reject_json_constant)
        except (OSError, json.JSONDecodeError) as exc:
            raise MachineProfileError(f"cannot load machine profile: {exc}") from exc
        return cls.from_dict(data)
