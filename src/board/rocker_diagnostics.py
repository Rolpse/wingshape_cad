"""Exact rocker-to-mesh chord deviation diagnostics.

The metrics are vertical centreline errors in millimetres. They quantify the
rocker component only, not transverse interpolation or the complete 3D surface.
"""
from __future__ import annotations

import math

from src.board.geometry import BoardMesh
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


def mesh_rocker_chord_deviation_mm(
    profile: LongitudinalProfile, mesh: BoardMesh, perimeter_samples: int
) -> float:
    """Return maximum rocker chord error over mesh rings and both tip caps.

    The mesh must use the board generator's layout: contiguous longitudinal
    rings of perimeter_samples vertices, followed by nose and tail cap centres.
    The two cap-centre X coordinates are included because the first/last ring
    is inset from the zero-width board tip. Intervals are split at profile
    knots so each exact cubic-Hermite diagnostic stays within one segment.

    This measures only the vertical rocker centreline contribution. It does
    not bound baseline station interpolation, transverse section error, rail
    shape error, or the full 3D Hausdorff distance.
    """
    if not isinstance(profile, LongitudinalProfile):
        raise ValueError("profile must be a LongitudinalProfile")
    if not isinstance(mesh, BoardMesh):
        raise ValueError("mesh must be a BoardMesh")
    if (isinstance(perimeter_samples, bool)
            or not isinstance(perimeter_samples, int)
            or perimeter_samples < 3):
        raise ValueError("perimeter_samples must be an integer >= 3")

    ring_vertex_count = len(mesh.vertices) - 2
    if ring_vertex_count < 2 * perimeter_samples or ring_vertex_count % perimeter_samples:
        raise ValueError("mesh vertex layout does not contain complete longitudinal rings")

    ring_count = ring_vertex_count // perimeter_samples
    ring_x: list[float] = []
    for ring_index in range(ring_count):
        start = ring_index * perimeter_samples
        x_values = [mesh.vertices[start + offset][0] for offset in range(perimeter_samples)]
        if not all(math.isfinite(x) for x in x_values):
            raise ValueError("mesh ring X coordinates must be finite")
        x_mm = x_values[0]
        if any(x != x_mm for x in x_values[1:]):
            raise ValueError("all vertices in a mesh ring must share one X coordinate")
        if x_mm < profile.start_x_mm or x_mm > profile.end_x_mm:
            raise ValueError("mesh ring lies outside the rocker profile domain")
        if ring_x and x_mm <= ring_x[-1]:
            raise ValueError("mesh ring X coordinates must be strictly increasing")
        ring_x.append(x_mm)

    cap_x = (mesh.vertices[-2][0], mesh.vertices[-1][0])
    if not all(math.isfinite(x) for x in cap_x):
        raise ValueError("mesh cap-centre X coordinates must be finite")
    if any(x < profile.start_x_mm or x > profile.end_x_mm for x in cap_x):
        raise ValueError("mesh cap centre lies outside the rocker profile domain")
    if not (cap_x[0] < ring_x[0] and cap_x[1] > ring_x[-1]):
        raise ValueError("nose and tail cap centres must bound the longitudinal mesh rings")

    # Include the cap-to-first-ring and last-ring-to-cap spans. Without these
    # intervals, a narrow but curved rocker near either tip could be omitted.
    longitudinal_x = [cap_x[0], *ring_x, cap_x[1]]
    maximum = 0.0
    knots = tuple(point.x_mm for point in profile.points[1:-1])
    for x0_mm, x1_mm in zip(longitudinal_x, longitudinal_x[1:]):
        interval = [x0_mm]
        interval.extend(knot for knot in knots if x0_mm < knot < x1_mm)
        interval.append(x1_mm)
        for left_mm, right_mm in zip(interval, interval[1:]):
            maximum = max(
                maximum, rocker_chord_deviation_mm(profile, left_mm, right_mm)
            )
    return maximum
