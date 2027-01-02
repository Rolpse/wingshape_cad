"""Conservative validator for the SurfWing CAD Estlcam UNO XYZ MVP.

This is a project-side static checker, not an Estlcam emulator and not a
machine-safety system. It deliberately supports only explicit G00/G01 moves.
Units and work zero are configured in Estlcam and cannot be inferred safely
from this NC dialect; the caller must supply the expected unit and envelope.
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


@dataclass(frozen=True)
class AxisLimit:
    minimum: float
    maximum: float

    def __post_init__(self) -> None:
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
                 require_unit_declaration: bool = False,
                 require_coordinate_mode: bool = False) -> None:
        if expected_unit not in (None, "mm", "inch"):
            raise ValueError("expected_unit must be 'mm', 'inch', or None")
        self.expected_unit = expected_unit
        self.axis_limits = dict(axis_limits or {})
        if maximum_feed is not None and (not math.isfinite(maximum_feed) or maximum_feed <= 0):
            raise ValueError("maximum_feed must be finite and > 0")
        self.maximum_feed = maximum_feed
        self.allow_arcs = allow_arcs
        self.allow_spindle_words = allow_spindle_words
        self.require_unit_declaration = require_unit_declaration
        self.require_coordinate_mode = require_coordinate_mode

    @staticmethod
    def _parse_finite_number(token: str) -> float:
        """Parse an ASCII decimal without silently accepting overflow/underflow."""
        value = float(token)
        if not math.isfinite(value):
            raise ValueError("numeric value overflows floating-point range")
        if value == 0.0 and any(char in "123456789" for char in token):
            raise ValueError("non-zero numeric value underflows floating-point range")
        return value

    @staticmethod
    def _strip_comment(line: str) -> str:
        """Remove parenthesized and semicolon comments without parsing comment text.

        A semicolon starts a line comment only outside a parenthesized comment.
        Nested and unmatched parentheses remain errors in executable text.
        """
        executable: list[str] = []
        in_comment = False
        for char in line:
            if in_comment:
                if char == ")":
                    in_comment = False
                elif char == "(":
                    raise ValueError("malformed or nested parenthesized comment")
                continue
            if char == ";":
                break
            if char == "(":
                in_comment = True
                continue
            if char == ")":
                raise ValueError("malformed or nested parenthesized comment")
            executable.append(char)
        if in_comment:
            raise ValueError("malformed or nested parenthesized comment")
        return "".join(executable).strip()

    def validate(self, program: str) -> ValidationReport:
        report = ValidationReport()
        position: dict[str, float] = {}
        declared_unit: str | None = None
        coordinate_mode: str | None = None
        motion_started = False
        if not program.strip():
            report.errors.append("NC program is empty")
            return report

        for line_no, raw in enumerate(program.splitlines(), start=1):
            try:
                line = self._strip_comment(raw)
            except ValueError as exc:
                report.errors.append(f"line {line_no}: {exc}")
                continue
            if not line:
                continue
            # A motion block is atomic: invalid words or coordinates must not
            # partially advance the parser's known position.
            line_error_count = len(report.errors)
            candidate_position = dict(position)
            tokens: list[tuple[str, str]] = []
            cursor = 0
            for match in _TOKEN_RE.finditer(line):
                if line[cursor:match.start()].strip():
                    report.errors.append(f"line {line_no}: invalid text or unsupported syntax near {line[cursor:match.start()]!r}")
                    tokens = []
                    break
                tokens.append((match.group(1).upper(), match.group(2)))
                cursor = match.end()
            else:
                if line[cursor:].strip():
                    report.errors.append(f"line {line_no}: trailing invalid syntax")
                    continue
            if not tokens:
                continue
            words: dict[str, list[str]] = {}
            for letter, value in tokens:
                if letter not in _ALLOWED_WORDS:
                    report.errors.append(f"line {line_no}: unsupported address {letter}")
                    continue
                words.setdefault(letter, []).append(value)
            if any(len(values) > 1 for values in words.values()):
                report.errors.append(f"line {line_no}: duplicate address word")
                continue
            if "N" in words and not re.fullmatch(r"[0-9]+", words["N"][0]):
                report.errors.append(f"line {line_no}: line number N must be an integer")
            if "S" in words and not self.allow_spindle_words:
                report.errors.append(f"line {line_no}: spindle word S disabled in draft machine profile")
            if "F" in words:
                try:
                    feed = self._parse_finite_number(words["F"][0])
                except ValueError:
                    report.errors.append(f"line {line_no}: feed F must be finite and representable")
                else:
                    if feed <= 0:
                        report.errors.append(f"line {line_no}: feed F must be finite and > 0")
                    elif self.maximum_feed is not None and feed > self.maximum_feed:
                        report.errors.append(f"line {line_no}: feed F={feed:g} exceeds configured maximum {self.maximum_feed:g}")
            g_values = words.get("G", [])
            if len(g_values) != 1:
                report.errors.append(f"line {line_no}: exactly one explicit G00 or G01 is required per motion line")
                continue
            g = g_values[0]
            if g in ("20", "21"):
                if set(words) - {"G", "N"}:
                    report.errors.append(f"line {line_no}: G20/G21 unit declaration must not contain motion or parameter words")
                    continue
                if motion_started:
                    report.errors.append(f"line {line_no}: G20/G21 unit declaration must precede all motion")
                    continue
                declared = "inch" if g == "20" else "mm"
                if self.expected_unit is not None and declared != self.expected_unit:
                    report.errors.append(f"line {line_no}: declared {declared} units conflict with configured {self.expected_unit} profile")
                    continue
                if declared_unit is not None and declared_unit != declared:
                    report.errors.append(f"line {line_no}: conflicting length-unit declarations")
                    continue
                # Modal state is committed only when the entire block is valid.
                if len(report.errors) != line_error_count:
                    continue
                declared_unit = declared
                continue
            if g in ("90", "91"):
                if set(words) - {"G", "N"}:
                    report.errors.append(f"line {line_no}: G90/G91 coordinate-mode declaration must not contain motion or parameter words")
                    continue
                # Do not let a malformed block change parser state.
                if len(report.errors) != line_error_count:
                    continue
                coordinate_mode = "absolute" if g == "90" else "incremental"
                continue
            if g not in _SUPPORTED_MOTION:
                if g in ("2", "02", "3", "03") and self.allow_arcs:
                    report.errors.append(f"line {line_no}: arcs are not implemented by this validator yet")
                else:
                    report.errors.append(f"line {line_no}: unsupported or disabled G-code G{g}")
                continue
            if self.require_unit_declaration and declared_unit is None:
                report.errors.append(f"line {line_no}: explicit G20 or G21 unit declaration is required before motion")
                continue
            if self.require_coordinate_mode and coordinate_mode is None:
                report.errors.append(f"line {line_no}: explicit G90 or G91 coordinate-mode declaration is required before motion")
                continue
            # A configured feed ceiling is meaningful only when every cutting
            # move supplies its own feed. Do not inherit an unknown modal F.
            if g in ("1", "01") and self.maximum_feed is not None and "F" not in words:
                report.errors.append(f"line {line_no}: explicit feed F is required for G01 with a configured maximum feed")
                continue
            axes = [axis for axis in ("X", "Y", "Z") if axis in words]
            if not axes:
                report.errors.append(f"line {line_no}: motion requires at least one XYZ coordinate")
                continue
            for axis in axes:
                try:
                    value = self._parse_finite_number(words[axis][0])
                except ValueError:
                    report.errors.append(f"line {line_no}: {axis} coordinate is not finite and representable")
                    continue
                if coordinate_mode == "incremental":
                    if axis not in position:
                        report.errors.append(f"line {line_no}: cannot resolve incremental {axis} move because current position is unknown")
                        continue
                    value = position[axis] + value
                    if not math.isfinite(value):
                        report.errors.append(f"line {line_no}: resolved {axis} position overflows floating-point range")
                        continue
                candidate_position[axis] = value
                limit = self.axis_limits.get(axis)
                if limit and not (limit.minimum <= value <= limit.maximum):
                    report.errors.append(f"line {line_no}: {axis}={value:g} outside configured range [{limit.minimum:g}, {limit.maximum:g}]")
            if len(report.errors) == line_error_count:
                position = candidate_position
                report.motion_lines += 1
                motion_started = True
        report.final_position = position
        if declared_unit is None:
            report.warnings.append("No G20/G21 declaration found; verify the Estlcam program length-unit setting before simulation.")
        if set(self.axis_limits) != {"X", "Y", "Z"}:
            report.warnings.append("Full XYZ travel-envelope check is unavailable until all machine limits are measured.")
        if not report.errors:
            report.warnings.append("Static validation only: this is not Estlcam simulation, collision checking, machine verification, or authorization to run the program.")
        return report
