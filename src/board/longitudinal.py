"""Longitudinal centreline profile primitives for board rocker/stringer geometry.

Coordinates are millimetres: x is the longitudinal board coordinate and z is
the vertical centreline offset. Tangent values are dimensionless dz/dx.
This module is independent of the legacy station loft until a later integration
step explicitly consumes the evaluated profile.
"""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class LongitudinalProfilePoint:
    """A rocker control point (x_mm, z_mm) with prescribed dz/dx tangent."""

    x_mm: float
    z_mm: float
    dz_dx: float

    def __post_init__(self) -> None:
        if not all(math.isfinite(value) for value in (self.x_mm, self.z_mm, self.dz_dx)):
            raise ValueError("Longitudinal profile values must be finite")


@dataclass(frozen=True)
class LongitudinalProfile:
    """Piecewise cubic-Hermite longitudinal profile in millimetres.

    Each knot stores an explicit tangent dz/dx. This avoids silently choosing
    boundary conditions and makes nose/tail rocker slopes editable parameters.
    Adjacent knots share their value and tangent, giving C1 continuity.
    """

    points: tuple[LongitudinalProfilePoint, ...]

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError("A longitudinal profile requires at least two points")
        for left, right in zip(self.points, self.points[1:]):
            if right.x_mm <= left.x_mm:
                raise ValueError("Longitudinal profile x coordinates must be strictly increasing")

    @property
    def start_x_mm(self) -> float:
        return self.points[0].x_mm

    @property
    def end_x_mm(self) -> float:
        return self.points[-1].x_mm

    def _segment(self, x_mm: float) -> tuple[LongitudinalProfilePoint, LongitudinalProfilePoint, float, float]:
        if not math.isfinite(x_mm):
            raise ValueError("x_mm must be finite")
        if x_mm < self.start_x_mm or x_mm > self.end_x_mm:
            raise ValueError("x_mm lies outside the longitudinal profile domain")
        for left, right in zip(self.points, self.points[1:]):
            if x_mm <= right.x_mm:
                span = right.x_mm - left.x_mm
                return left, right, (x_mm - left.x_mm) / span, span
        left, right = self.points[-2], self.points[-1]
        span = right.x_mm - left.x_mm
        return left, right, 1.0, span

    def evaluate(self, x_mm: float) -> float:
        """Evaluate rocker/stringer z in mm at longitudinal coordinate x_mm."""
        p0, p1, t, h = self._segment(x_mm)
        t2, t3 = t * t, t * t * t
        h00 = 2.0 * t3 - 3.0 * t2 + 1.0
        h10 = t3 - 2.0 * t2 + t
        h01 = -2.0 * t3 + 3.0 * t2
        h11 = t3 - t2
        return (h00 * p0.z_mm + h10 * h * p0.dz_dx
                + h01 * p1.z_mm + h11 * h * p1.dz_dx)

    def derivative(self, x_mm: float) -> float:
        """Return the dimensionless local slope dz/dx."""
        p0, p1, t, h = self._segment(x_mm)
        t2 = t * t
        dh00 = 6.0 * t2 - 6.0 * t
        dh10 = 3.0 * t2 - 4.0 * t + 1.0
        dh01 = -6.0 * t2 + 6.0 * t
        dh11 = 3.0 * t2 - 2.0 * t
        return (dh00 * p0.z_mm / h + dh10 * p0.dz_dx
                + dh01 * p1.z_mm / h + dh11 * p1.dz_dx)

    def sample(self, count: int) -> tuple[tuple[float, float], ...]:
        """Return evenly spaced (x_mm, z_mm) samples including both endpoints."""
        if count < 2:
            raise ValueError("At least two samples are required")
        span = self.end_x_mm - self.start_x_mm
        return tuple(
            (x := self.start_x_mm + span * index / (count - 1), self.evaluate(x))
            for index in range(count)
        )
