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
            span_mm = right.x_mm - left.x_mm
            if not math.isfinite(span_mm) or span_mm <= 0.0:
                raise ValueError(
                    "Longitudinal profile x intervals must be finite and strictly increasing"
                )
            inverse_span = 1.0 / span_mm
            if not math.isfinite(inverse_span * inverse_span):
                raise ValueError(
                    "Longitudinal profile x interval is too small for stable second derivatives"
                )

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

    def second_derivative(self, x_mm: float) -> float:
        """Return d²z/dx² in 1/mm for the active cubic-Hermite segment."""
        p0, p1, t, h = self._segment(x_mm)
        d2h00 = 12.0 * t - 6.0
        d2h10 = 6.0 * t - 4.0
        d2h01 = -12.0 * t + 6.0
        d2h11 = 6.0 * t - 2.0
        return (
            d2h00 * p0.z_mm / (h * h)
            + d2h10 * p0.dz_dx / h
            + d2h01 * p1.z_mm / (h * h)
            + d2h11 * p1.dz_dx / h
        )

    def second_derivative_sides(self, x_mm: float) -> tuple[float, float]:
        """Return left/right d²z/dx² limits at an interior profile knot.

        Cubic-Hermite interpolation is C1 by construction, but adjacent
        segments need not share second derivatives. This reports the exact
        one-sided limits at a stored interior knot, in 1/mm. It is a G2
        diagnostic; it does not smooth or modify the profile.
        """
        if not math.isfinite(x_mm):
            raise ValueError("x_mm must be finite")
        knot_index = next(
            (index for index in range(1, len(self.points) - 1)
             if self.points[index].x_mm == x_mm),
            None,
        )
        if knot_index is None:
            raise ValueError("x_mm must match an interior profile knot")

        def segment_limit(
            left: LongitudinalProfilePoint,
            right: LongitudinalProfilePoint,
            t: float,
        ) -> float:
            h = right.x_mm - left.x_mm
            d2h00 = 12.0 * t - 6.0
            d2h10 = 6.0 * t - 4.0
            d2h01 = -12.0 * t + 6.0
            d2h11 = 6.0 * t - 2.0
            return (
                d2h00 * left.z_mm / (h * h)
                + d2h10 * left.dz_dx / h
                + d2h01 * right.z_mm / (h * h)
                + d2h11 * right.dz_dx / h
            )

        knot = self.points[knot_index]
        left_limit = segment_limit(self.points[knot_index - 1], knot, 1.0)
        right_limit = segment_limit(knot, self.points[knot_index + 1], 0.0)
        return left_limit, right_limit

    def second_derivative_jumps(self) -> tuple[tuple[float, float, float, float], ...]:
        """Report second-derivative jumps at every interior knot.

        Each result is (x_mm, left_d2z_dx2, right_d2z_dx2, abs_jump), with
        derivative values and jump measured in 1/mm. The report is ordered by
        increasing X and is empty when the profile has no interior knots.
        """
        reports = []
        for knot in self.points[1:-1]:
            left, right = self.second_derivative_sides(knot.x_mm)
            reports.append((knot.x_mm, left, right, abs(left - right)))
        return tuple(reports)

    def with_c2_continuity(self) -> "LongitudinalProfile":
        """Return a profile with C2-continuous Hermite segments.

        Knot X/Z coordinates and the two endpoint tangents are preserved.
        Interior tangents are solved from equality of the exact one-sided
        second derivatives at every interior knot. This is a clamped cubic
        spline construction; it changes interior slopes and does not impose
        monotonicity or prevent geometric overshoot.
        """
        point_count = len(self.points)
        if point_count == 2:
            return self

        interior_count = point_count - 2
        diagonal: list[float] = []
        upper: list[float] = []
        rhs: list[float] = []

        for row, point_index in enumerate(range(1, point_count - 1)):
            previous = self.points[point_index - 1]
            current = self.points[point_index]
            following = self.points[point_index + 1]
            h_left = current.x_mm - previous.x_mm
            h_right = following.x_mm - current.x_mm

            lower_coefficient = 2.0 / h_left
            upper_coefficient = 2.0 / h_right
            diagonal.append(4.0 / h_left + 4.0 / h_right)
            upper.append(upper_coefficient if row < interior_count - 1 else 0.0)

            value = (
                6.0 * (current.z_mm - previous.z_mm) / (h_left * h_left)
                - 6.0 * (current.z_mm - following.z_mm) / (h_right * h_right)
            )
            if row == 0:
                value -= lower_coefficient * self.points[0].dz_dx
            if row == interior_count - 1:
                value -= upper_coefficient * self.points[-1].dz_dx
            rhs.append(value)

        # Thomas algorithm for the strictly diagonally-dominant tridiagonal
        # system. All off-diagonal entries are positive and the diagonal is
        # their sum plus a positive margin for positive segment lengths.
        modified_upper = [0.0] * interior_count
        modified_rhs = [0.0] * interior_count
        denominator = diagonal[0]
        if not math.isfinite(denominator) or denominator <= 0.0:
            raise ValueError("C2 interpolation is numerically ill-conditioned")
        modified_upper[0] = upper[0] / denominator
        modified_rhs[0] = rhs[0] / denominator

        for row in range(1, interior_count):
            previous_index = row - 1
            point_index = row + 1
            h_left = self.points[point_index].x_mm - self.points[point_index - 1].x_mm
            lower_coefficient = 2.0 / h_left
            denominator = diagonal[row] - lower_coefficient * modified_upper[previous_index]
            if not math.isfinite(denominator) or denominator <= 0.0:
                raise ValueError("C2 interpolation is numerically ill-conditioned")
            modified_upper[row] = (
                upper[row] / denominator if row < interior_count - 1 else 0.0
            )
            modified_rhs[row] = (
                rhs[row] - lower_coefficient * modified_rhs[previous_index]
            ) / denominator

        interior_slopes = [0.0] * interior_count
        interior_slopes[-1] = modified_rhs[-1]
        for row in range(interior_count - 2, -1, -1):
            interior_slopes[row] = (
                modified_rhs[row] - modified_upper[row] * interior_slopes[row + 1]
            )

        if not all(math.isfinite(slope) for slope in interior_slopes):
            raise ValueError("C2 interpolation produced non-finite tangent values")

        slopes = (
            self.points[0].dz_dx,
            *interior_slopes,
            self.points[-1].dz_dx,
        )
        return LongitudinalProfile(tuple(
            LongitudinalProfilePoint(point.x_mm, point.z_mm, slope)
            for point, slope in zip(self.points, slopes)
        ))

    def curvature(self, x_mm: float) -> float:
        """Return signed-independent planar curvature magnitude in 1/mm."""
        slope = self.derivative(x_mm)
        return abs(self.second_derivative(x_mm)) / (1.0 + slope * slope) ** 1.5

    def adaptive_sample(
        self, max_deviation_mm: float, max_depth: int = 20
    ) -> tuple[tuple[float, float], ...]:
        """Adaptively sample with an exact per-segment cubic chord-deviation test.

        For each candidate interval, the difference between the Hermite cubic
        and its endpoint chord is a cubic polynomial in normalized t. Its
        extrema occur at endpoints or roots of a quadratic derivative. Testing
        those extrema gives the true maximum vertical deviation for that
        interval (up to floating-point rounding), rather than probing a few
        fixed fractions.
        """
        if not math.isfinite(max_deviation_mm) or max_deviation_mm <= 0.0:
            raise ValueError("max_deviation_mm must be finite and positive")
        if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth < 1:
            raise ValueError("max_depth must be a positive integer")

        result: list[tuple[float, float]] = []

        def maximum_chord_deviation(x0: float, x1: float) -> float:
            # The interval is contained in one original Hermite segment.
            # Reparameterize its endpoint values/slopes to a local Hermite cubic.
            z0, z1 = self.evaluate(x0), self.evaluate(x1)
            m0, m1 = self.derivative(x0), self.derivative(x1)
            a = 2.0 * z0 - 2.0 * z1 + (x1 - x0) * (m0 + m1)
            b = -3.0 * z0 + 3.0 * z1 - (x1 - x0) * (2.0 * m0 + m1)
            c = (x1 - x0) * m0 - (z1 - z0)

            candidates = [0.0, 1.0]
            qa, qb, qc = 3.0 * a, 2.0 * b, c
            coefficient_scale = max(abs(qa), abs(qb), abs(qc))
            linear_threshold = 16.0 * math.ulp(1.0) * coefficient_scale
            if abs(qa) <= linear_threshold:
                if abs(qb) > linear_threshold:
                    root = -qc / qb
                    if 0.0 < root < 1.0:
                        candidates.append(root)
            else:
                product = 4.0 * qa * qc
                discriminant = qb * qb - product
                discriminant_roundoff = (
                    32.0 * math.ulp(1.0) * (qb * qb + abs(product))
                )
                if discriminant >= -discriminant_roundoff:
                    root_disc = math.sqrt(max(0.0, discriminant))
                    # The q-form avoids cancellation when |qb| is close to
                    # sqrt(discriminant); the second root follows from Vieta.
                    q_value = -0.5 * (qb + math.copysign(root_disc, qb))
                    if q_value == 0.0:
                        roots = (-qb / (2.0 * qa),)
                    else:
                        roots = (q_value / qa, qc / q_value)
                    for root in roots:
                        if 0.0 < root < 1.0:
                            candidates.append(root)
            return max(abs(((a * t + b) * t + c) * t) for t in candidates)

        def refine(x0: float, z0: float, x1: float, z1: float, depth: int) -> None:
            if maximum_chord_deviation(x0, x1) <= max_deviation_mm:
                result.append((x1, z1))
                return
            if depth >= max_depth:
                raise ValueError(
                    "Adaptive sampling reached max_depth before meeting deviation tolerance"
                )
            xm = x0 + 0.5 * (x1 - x0)
            zm = self.evaluate(xm)
            refine(x0, z0, xm, zm, depth + 1)
            refine(xm, zm, x1, z1, depth + 1)

        result.append((self.start_x_mm, self.evaluate(self.start_x_mm)))
        for left, right in zip(self.points, self.points[1:]):
            refine(left.x_mm, left.z_mm, right.x_mm, right.z_mm, 0)
        return tuple(result)

    def sample(self, count: int) -> tuple[tuple[float, float], ...]:
        """Return evenly spaced (x_mm, z_mm) samples including both endpoints."""
        if isinstance(count, bool) or not isinstance(count, int):
            raise ValueError("count must be an integer")
        if count < 2:
            raise ValueError("At least two samples are required")
        span = self.end_x_mm - self.start_x_mm
        return tuple(
            (x := self.start_x_mm + span * index / (count - 1), self.evaluate(x))
            for index in range(count)
        )
