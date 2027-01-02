"""Closed triangle-mesh loft for analytic transverse board sections.

Additive path: legacy BoardStation mesh generation remains unchanged. Deck and
bottom samples share a normalized lateral grid; longitudinal interpolation is
performed on evaluated surface samples, not profile-control-point indices.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Sequence

from src.board.longitudinal import LongitudinalProfile
from src.board.sections import BoardCrossSection, interpolate_cross_section


@dataclass(frozen=True)
class SectionLoftMesh:
    vertices: tuple[tuple[float, float, float], ...]
    faces: tuple[tuple[int, int, int], ...]

    def edge_use_counts(self) -> dict[tuple[int, int], int]:
        counts: dict[tuple[int, int], int] = {}
        for a, b, c in self.faces:
            for p, q in ((a, b), (b, c), (c, a)):
                edge = (p, q) if p < q else (q, p)
                counts[edge] = counts.get(edge, 0) + 1
        return counts

    @property
    def is_watertight(self) -> bool:
        return bool(self.faces) and all(n == 2 for n in self.edge_use_counts().values())

    def signed_volume_mm3(self) -> float:
        total = 0.0
        for a, b, c in self.faces:
            p, q, r = self.vertices[a], self.vertices[b], self.vertices[c]
            total += (p[0] * (q[1]*r[2] - q[2]*r[1])
                      - p[1] * (q[0]*r[2] - q[2]*r[0])
                      + p[2] * (q[0]*r[1] - q[1]*r[0]))
        return total / 6.0

    @property
    def volume_litres(self) -> float:
        return abs(self.signed_volume_mm3()) / 1_000_000.0


def generate_section_loft_mesh(
    sections: Sequence[BoardCrossSection],
    lateral_samples: int = 48,
    longitudinal_samples_per_interval: int = 1,
    rocker_profile: LongitudinalProfile | None = None,
    rocker_max_deviation_mm: float | None = None,
    section_max_deviation_mm: float | None = None,
) -> SectionLoftMesh:
    """Loft sections to a closed hull, optionally using adaptive rocker stations.

    Each interval is linearly interpolated in X, width, and evaluated deck/
    bottom sample values. The optional rocker tolerance inserts the profile's
    analytically checked chord-deviation samples into the same ring schedule
    used by both deck and bottom. ``section_max_deviation_mm`` optionally
    refines each interval against the interpolated analytic section at 15 evenly
    spaced interior X probes, measuring vertical deck/bottom chord error over
    the lateral grid. This remains a sampled criterion, not a continuous bound.
    This sampled criterion is not a certified continuous-surface bound.
    """
    if len(sections) < 2:
        raise ValueError("At least two longitudinal sections are required")
    if isinstance(lateral_samples, bool) or not isinstance(lateral_samples, int):
        raise ValueError("lateral_samples must be an integer")
    if lateral_samples < 4 or lateral_samples % 2:
        raise ValueError("lateral_samples must be even and >= 4")
    if (isinstance(longitudinal_samples_per_interval, bool)
            or not isinstance(longitudinal_samples_per_interval, int)):
        raise ValueError("longitudinal_samples_per_interval must be an integer")
    if longitudinal_samples_per_interval < 1:
        raise ValueError("longitudinal_samples_per_interval must be >= 1")
    xs = [section.x_mm for section in sections]
    if any(not math.isfinite(x) for x in xs) or any(b <= a for a, b in zip(xs, xs[1:])):
        raise ValueError("Sections must have strictly increasing x_mm")
    for section in sections:
        section.validate()
    if rocker_profile is not None and (
        rocker_profile.start_x_mm > xs[0] or rocker_profile.end_x_mm < xs[-1]
    ):
        raise ValueError("Rocker profile must cover the complete section X domain")
    if rocker_max_deviation_mm is not None:
        if not math.isfinite(rocker_max_deviation_mm) or rocker_max_deviation_mm <= 0.0:
            raise ValueError("rocker_max_deviation_mm must be finite and positive")
        if rocker_profile is None:
            raise ValueError("Adaptive rocker sampling requires a rocker_profile")

    if section_max_deviation_mm is not None and (
        not math.isfinite(section_max_deviation_mm) or section_max_deviation_mm <= 0.0
    ):
        raise ValueError("section_max_deviation_mm must be finite and positive")

    u_values = [-1.0 + 2.0*i/lateral_samples for i in range(lateral_samples+1)]

    def section_values(section: BoardCrossSection):
        pairs = [section.evaluate(u) for u in u_values]
        return (section.width_mm, [pair[1] for pair in pairs],
                [pair[0] for pair in pairs])

    def interpolated_values(left: BoardCrossSection, right: BoardCrossSection, x: float):
        return section_values(interpolate_cross_section(left, right, x))

    adaptive_x: set[float] = set()
    if rocker_profile is not None and rocker_max_deviation_mm is not None:
        adaptive_x.update(
            x for x, _ in rocker_profile.adaptive_sample(rocker_max_deviation_mm)
            if xs[0] <= x <= xs[-1]
        )

    # Refine the analytic section-parameter interpolation where its evaluated
    # deck/bottom differs from the straight 3D chord between interval endpoints.
    if section_max_deviation_mm is not None:
        for left, right in zip(sections, sections[1:]):
            def refine(x0: float, x1: float, depth: int) -> None:
                span = x1 - x0
                v0 = interpolated_values(left, right, x0)
                v1 = interpolated_values(left, right, x1)
                maximum = 0.0
                # Probe quarter, midpoint and three-quarter positions. A
                # midpoint-only test can miss odd-symmetric interpolation error.
                for probe_index in range(1, 16):
                    fraction = probe_index / 16.0
                    x_probe = x0 + fraction * span
                    probe = interpolated_values(left, right, x_probe)
                    for index in range(len(u_values)):
                        for actual, a, b in (
                            (probe[1][index], v0[1][index], v1[1][index]),
                            (probe[2][index], v0[2][index], v1[2][index]),
                        ):
                            chord = a + fraction * (b - a)
                            maximum = max(maximum, abs(actual - chord))
                if maximum <= section_max_deviation_mm:
                    return
                if depth >= 16:
                    raise ValueError(
                        "Adaptive section sampling reached max_depth before meeting deviation tolerance"
                    )
                xm = x0 + 0.5 * span
                adaptive_x.add(xm)
                refine(x0, xm, depth + 1)
                refine(xm, x1, depth + 1)

            refine(left.x_mm, right.x_mm, 0)

    # Every inserted ring is evaluated from the same analytic section
    # interpolation used by the adaptive error estimator.
    ring_samples = []
    for interval, (left, right) in enumerate(zip(sections, sections[1:])):
        span = right.x_mm - left.x_mm
        interval_x = {
            left.x_mm + span * step / longitudinal_samples_per_interval
            for step in range(longitudinal_samples_per_interval)
        }
        interval_x.update(x for x in adaptive_x if left.x_mm <= x < right.x_mm)
        for x in sorted(interval_x):
            if section_max_deviation_mm is not None:
                width, deck, bottom = interpolated_values(left, right, x)
            else:
                # Preserve the original linear interpolation of evaluated
                # surface samples unless adaptive section control is requested.
                left_values, right_values = section_values(left), section_values(right)
                t = (x - left.x_mm) / span
                width = left_values[0] + (right_values[0] - left_values[0]) * t
                deck = [a + (b-a)*t for a,b in zip(left_values[1],right_values[1])]
                bottom = [a + (b-a)*t for a,b in zip(left_values[2],right_values[2])]
            if rocker_profile is not None:
                offset = rocker_profile.evaluate(x)
                deck = [z + offset for z in deck]
                bottom = [z + offset for z in bottom]
            if width <= 0 or any(d-b <= 0.1 for d,b in zip(deck,bottom)):
                raise ValueError(f"Interpolated section at x={x:g} mm has invalid width/thickness")
            ring_samples.append((x,width,deck,bottom))

    last = sections[-1]
    width, deck, bottom = section_values(last)
    if rocker_profile is not None:
        offset = rocker_profile.evaluate(last.x_mm)
        deck = [z + offset for z in deck]
        bottom = [z + offset for z in bottom]
    ring_samples.append((last.x_mm,width,deck,bottom))
    if any(b[0] <= a[0] for a,b in zip(ring_samples,ring_samples[1:])):
        raise ValueError("Interpolated loft rings must be strictly increasing in x")

    ring_size = 2*(lateral_samples+1)
    vertices: list[tuple[float,float,float]] = []
    for x,width,deck,bottom in ring_samples:
        for i,u in enumerate(u_values):
            vertices.append((x,u*width/2.0,deck[i]))
        for i in range(lateral_samples,-1,-1):
            u=u_values[i]
            vertices.append((x,u*width/2.0,bottom[i]))

    faces: list[tuple[int,int,int]]=[]
    for station_index in range(len(ring_samples)-1):
        a0,b0=station_index*ring_size,(station_index+1)*ring_size
        for j in range(ring_size):
            j2=(j+1)%ring_size
            faces.append((a0+j,b0+j,b0+j2))
            faces.append((a0+j,b0+j2,a0+j2))

    for end_index,section in ((0,sections[0]),(len(ring_samples)-1,sections[-1])):
        bottom,deck=section.evaluate(0.0)
        if rocker_profile is not None:
            offset = rocker_profile.evaluate(section.x_mm)
            bottom += offset
            deck += offset
        cap_id=len(vertices)
        vertices.append((section.x_mm,0.0,(bottom+deck)/2.0))
        base=end_index*ring_size
        for j in range(ring_size):
            j2=(j+1)%ring_size
            if end_index==0:
                faces.append((cap_id,base+j,base+j2))
            else:
                faces.append((cap_id,base+j2,base+j))

    mesh=SectionLoftMesh(tuple(vertices),tuple(faces))
    if not mesh.is_watertight:
        raise RuntimeError("Section loft is not watertight")
    if not math.isfinite(mesh.volume_litres) or mesh.volume_litres<=1e-9:
        raise RuntimeError("Section loft has zero or invalid volume")
    return mesh
