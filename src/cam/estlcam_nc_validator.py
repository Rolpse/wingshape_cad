"""Conservative validator for the SurfWing CAD Estlcam UNO XYZ MVP.

Static syntax/range checking only. This is not an Estlcam emulator or a
machine-safety system. Only explicit G00/G01 linear moves are supported.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
import re
from typing import Mapping

_NUMBER = r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)"
_TOKEN_RE = re.compile(rf"([A-Za-z])({_NUMBER})")
_ALLOWED_WORDS = {"N", "G", "X", "Y", "Z", "F", "S"}
_SUPPORTED_MOTION = {"0", "00", "1", "01"}
_PROFILE_MODAL_CODES = {"20", "21", "90", "91"}


@dataclass(frozen=True)
class AxisLimit:
    minimum: float
    maximum: float

    def __post_init__(self) -> None:
        values = (self.minimum, self.maximum)
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               for value in values):
            raise ValueError("axis limits must be numeric values, not bool")
        if (not math.isfinite(self.minimum) or not math.isfinite(self.maximum)
                or self.minimum >= self.maximum):
            raise ValueError("axis limits must be finite and minimum < maximum")


@dataclass
class ValidationReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    motion_lines: int = 0
    final_position: dict[str, float] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errors


class EstlcamNCValidator:
    """Fail-closed checker for a deliberately restricted Estlcam NC subset."""

    def __init__(self, *, expected_unit: str | None = None,
                 axis_limits: Mapping[str, AxisLimit] | None = None,
                 maximum_feed: float | None = None,
                 allow_arcs: bool = False, allow_spindle_words: bool = False,
                 require_full_position: bool = False) -> None:
        if expected_unit not in (None, "mm", "inch"):
            raise ValueError("expected_unit must be 'mm', 'inch', or None")
        self.expected_unit = expected_unit
        self.axis_limits = dict(axis_limits or {})
        if set(self.axis_limits) - {"X", "Y", "Z"}:
            raise ValueError("axis_limits may contain only X, Y, Z")
        if maximum_feed is not None and (
            isinstance(maximum_feed, bool)
            or not isinstance(maximum_feed, (int, float))
            or not math.isfinite(maximum_feed)
            or maximum_feed <= 0
        ):
            raise ValueError("maximum_feed must be a finite numeric value > 0, not bool")
        self.maximum_feed = maximum_feed
        self.allow_arcs = allow_arcs
        self.allow_spindle_words = allow_spindle_words
        self.require_full_position = require_full_position

    @staticmethod
    def _parse_finite_number(token: str) -> float:
        """Parse an ASCII decimal without silent overflow or non-zero underflow."""
        if not re.fullmatch(_NUMBER, token, flags=re.ASCII):
            raise ValueError("invalid ASCII decimal")
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("numeric value overflows floating-point range")
        if value == 0.0 and any(char in "123456789" for char in token):
            raise ValueError("non-zero numeric value underflows floating-point range")
        return value

    @staticmethod
    def _strip_comment(line: str) -> str:
        if line.count("(") != line.count(")") or line.count("(") > 1:
            raise ValueError("malformed or nested parenthesized comment")
        return re.sub(r"\([^()]*\)", "", line).strip()

    def validate(self, program: str) -> ValidationReport:
        report = ValidationReport()
        position: dict[str, float] = {}
        if not isinstance(program, str) or not program.strip():
            report.errors.append("NC program is empty or not text")
            return report

        for line_no, raw in enumerate(program.splitlines(), start=1):
            try:
                line = self._strip_comment(raw)
            except ValueError as exc:
                report.errors.append(f"line {line_no}: {exc}")
                continue
            if not line:
                continue
            tokens: list[tuple[str, str]] = []
            cursor = 0
            malformed = False
            for match in _TOKEN_RE.finditer(line):
                if line[cursor:match.start()].strip():
                    report.errors.append(
                        f"line {line_no}, column {cursor + len(line[cursor:match.start()]) - len(line[cursor:match.start()].lstrip()) + 1}: invalid text or unsupported syntax near {line[cursor:match.start()]!r}"
                    )
                    malformed = True
                    break
                tokens.append((match.group(1).upper(), match.group(2)))
                cursor = match.end()
            if malformed:
                continue
            if line[cursor:].strip():
                report.errors.append(f"line {line_no}, column {cursor + len(line[cursor:].rstrip()) - len(line[cursor:].rstrip().lstrip()) + 1}: trailing invalid syntax")
                continue
            if not tokens:
                report.errors.append(f"line {line_no}: no valid NC words")
                continue

            words: dict[str, list[str]] = {}
            unsupported = False
            for letter, value in tokens:
                if letter not in _ALLOWED_WORDS:
                    report.errors.append(f"line {line_no}: unsupported address {letter}")
                    unsupported = True
                    continue
                words.setdefault(letter, []).append(value)
            if unsupported:
                continue
            if any(len(values) > 1 for values in words.values()):
                report.errors.append(f"line {line_no}: duplicate address word")
                continue
            if "N" in words and not re.fullmatch(r"[0-9]+", words["N"][0], flags=re.ASCII):
                report.errors.append(f"line {line_no}: line number N must be unsigned ASCII integer")
                continue
            if "S" in words and not self.allow_spindle_words:
                report.errors.append(f"line {line_no}: spindle word S disabled in draft machine profile")
                continue

            if "F" in words:
                try:
                    feed = self._parse_finite_number(words["F"][0])
                except ValueError as exc:
                    report.errors.append(f"line {line_no}: invalid feed F: {exc}")
                    continue
                if feed <= 0:
                    report.errors.append(f"line {line_no}: feed F must be > 0")
                    continue
                if self.maximum_feed is not None and feed > self.maximum_feed:
                    report.errors.append(
                        f"line {line_no}: feed F={feed:g} exceeds configured maximum {self.maximum_feed:g}"
                    )
                    continue

            g_values = words.get("G", [])
            if len(g_values) != 1:
                report.errors.append(f"line {line_no}: exactly one explicit G00 or G01 is required per motion line")
                continue
            g = g_values[0]
            if g in _PROFILE_MODAL_CODES:
                mode = "unit" if g in ("20", "21") else "distance"
                report.errors.append(
                    f"line {line_no}: G{g} modal {mode} mode is unsupported; "
                    "units come from the machine profile and only absolute G00/G01 moves are accepted"
                )
                continue
            if g not in _SUPPORTED_MOTION:
                if g in ("2", "02", "3", "03") and self.allow_arcs:
                    report.errors.append(f"line {line_no}: arcs are not implemented by this validator yet")
                else:
                    report.errors.append(f"line {line_no}: unsupported or disabled G-code G{g}")
                continue
            if g in ("0", "00") and "F" in words:
                report.errors.append(
                    f"line {line_no}: feed word F is not accepted on rapid G00 moves"
                )
                continue
            if g in ("1", "01") and self.maximum_feed is not None and "F" not in words:
                report.errors.append(
                    f"line {line_no}: explicit feed F is required when a maximum feed is configured; "
                    "modal feed state cannot be verified by this static validator"
                )
                continue
            axes = [axis for axis in ("X", "Y", "Z") if axis in words]
            if not axes:
                report.errors.append(f"line {line_no}: motion requires at least one XYZ coordinate")
                continue
            if self.require_full_position and not position and set(axes) != {"X", "Y", "Z"}:
                report.errors.append(
                    f"line {line_no}: initial position must establish X, Y, and Z explicitly"
                )
                continue

            line_position = dict(position)
            line_failed = False
            for axis in axes:
                try:
                    value = self._parse_finite_number(words[axis][0])
                except ValueError as exc:
                    report.errors.append(f"line {line_no}: invalid {axis} coordinate: {exc}")
                    line_failed = True
                    continue
                limit = self.axis_limits.get(axis)
                if limit is not None and not (limit.minimum <= value <= limit.maximum):
                    report.errors.append(
                        f"line {line_no}: {axis}={value:g} outside configured range "
                        f"[{limit.minimum:g}, {limit.maximum:g}]"
                    )
                    line_failed = True
                    continue
                line_position[axis] = value
            if line_failed:
                continue
            position = line_position
            report.motion_lines += 1

        report.final_position = position
        if self.expected_unit is None:
            report.warnings.append(
                "Units are not encoded by this restricted Estlcam dialect; verify the Estlcam program length-unit setting."
            )
        if set(self.axis_limits) != {"X", "Y", "Z"}:
            report.warnings.append(
                "Full XYZ travel-envelope check is unavailable until all machine limits are measured."
            )
        if not report.errors:
            report.warnings.append(
                "Static validation only: not Estlcam simulation, collision checking, machine verification, or authorization."
            )
        return report
