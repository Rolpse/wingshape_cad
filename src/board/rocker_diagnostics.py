"""Exact rocker-to-chord deviation diagnostics.

The metric is the maximum vertical difference between a Hermite rocker segment
and the straight chord joining two X positions. It is exact for the cubic
segment up to floating-point rounding; intervals may not cross a stored knot.
"""
from __future__ import annotations

import math

from src.board.longitudinal import LongitudinalProfile


def rocker_chord_deviation_mm(
    profile: LongitudinalProfile, x0_mm: float, x1_mm: float
) -> float:
    """Return the exact maximum |rocker - endpoint chord| over [x0, x1].

    The interval must lie within one cubic-Hermite segment. Both endpoints may
    coincide with segment knots. The result is a vertical distance in mm.
    """
    if not isinstance(profile, LongitudinalProfile):
        raise ValueError("profile must be a LongitudinalProfile")
    if not math.isfinite(x0_mm) or not math.isfinite(x1_mm):
        raise ValueError("chord interval coordinates must be finite")
    if x1_mm <= x0_mm:
        raise ValueError("chord interval must have positive length")
    if x0_mm < profile.start_x_mm or x1_mm > profile.end_x_mm:
        raise ValueError("chord interval must lie inside the profile domain")
    if any(x0_mm < point.x_mm < x1_mm for point in profile.points[1:-1]):
        raise ValueError("chord interval must not cross an internal profile knot")

    span = x1_mm - x0_mm
    z0, z1 = profile.evaluate(x0_mm), profile.evaluate(x1_mm)
    m0, m1 = profile.derivative(x0_mm), profile.derivative(x1_mm)

    # Difference from the endpoint chord is a*t^3 + b*t^2 + c*t.
    a = 2.0 * z0 - 2.0 * z1 + span * (m0 + m1)
    b = -3.0 * z0 + 3.0 * z1 - span * (2.0 * m0 + m1)
    c = span * m0 - (z1 - z0)

    qa, qb, qc = 3.0 * a, 2.0 * b, c
    candidates = [0.0, 1.0]
    scale = max(abs(qa), abs(qb), abs(qc))
    threshold = 16.0 * math.ulp(1.0) * scale
    if abs(qa) <= threshold:
        if abs(qb) > threshold:
            root = -qc / qb
            if 0.0 < root < 1.0:
                candidates.append(root)
    else:
        product = 4.0 * qa * qc
        discriminant = qb * qb - product
        roundoff = 32.0 * math.ulp(1.0) * (qb * qb + abs(product))
        if discriminant >= -roundoff:
            root_disc = math.sqrt(max(0.0, discriminant))
            q_value = -0.5 * (qb + math.copysign(root_disc, qb))
            if q_value == 0.0:
                roots = (-qb / (2.0 * qa),)
            else:
                roots = (q_value / qa, qc / q_value)
            candidates.extend(root for root in roots if 0.0 < root < 1.0)

    deviation = max(abs(((a * t + b) * t + c) * t) for t in candidates)
    if not math.isfinite(deviation):
        raise ValueError("chord deviation is not finite")
    return deviation
