"""Import standalone SurfWing outline-editor JSON into Shape Document v0.2.0.

The editor stores screen-planform coordinates as (transverse, longitudinal).
The canonical document stores board planform coordinates as (longitudinal,
transverse). This adapter performs that axis mapping, updates station widths
from the imported outline, and invalidates derived properties.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import uuid
from pathlib import Path
from typing import Any

from src.domain.shape_document import (
    dumps_document,
    migrate_document_0_1_to_0_2,
    validate_shape_document,
)


CONTINUITY = {
    "corner": "corner",
    "smooth": "smooth_aligned",
    "smooth_aligned": "smooth_aligned",
    "symmetric": "symmetric",
}


def _finite_number(value: Any, label: str) -> float:
    # JSON booleans are Python integers, but must never be accepted as dimensions.
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a JSON number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{label} is outside the supported numeric range") from exc
    if not math.isfinite(number):
        raise ValueError(f"{label} contains a non-finite number")
    return number


def _finite_pair(value: Any, label: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ValueError(f"{label} must contain exactly two millimetre coordinates")
    return (
        _finite_number(value[0], f"{label}[0]"),
        _finite_number(value[1], f"{label}[1]"),
    )


def _bezier(p0, p1, p2, p3, t: float) -> tuple[float, float]:
    u = 1.0 - t
    return (
        u*u*u*p0[0] + 3*u*u*t*p1[0] + 3*u*t*t*p2[0] + t*t*t*p3[0],
        u*u*u*p0[1] + 3*u*u*t*p1[1] + 3*u*t*t*p2[1] + t*t*t*p3[1],
    )


def _point_segment_distance(point, start, end) -> float:
    dx, dy = end[0] - start[0], end[1] - start[1]
    length_squared = dx * dx + dy * dy
    if length_squared <= 1e-30:
        return math.dist(point, start)
    projection = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / length_squared
    projection = max(0.0, min(1.0, projection))
    closest = (start[0] + projection * dx, start[1] + projection * dy)
    return math.dist(point, closest)


def _bezier_flatness(p0, p1, p2, p3) -> float:
    """Bound obvious chord deviation, including collinear control-point overshoot."""
    deviation = max(
        _point_segment_distance(p1, p0, p3),
        _point_segment_distance(p2, p0, p3),
    )
    control_polygon_length = (
        math.dist(p0, p1) + math.dist(p1, p2) + math.dist(p2, p3)
    )
    chord_length = math.dist(p0, p3)
    return max(deviation, 0.5 * (control_polygon_length - chord_length))


def _split_bezier_half(p0, p1, p2, p3):
    """Split a cubic at t=0.5 using De Casteljau's construction."""
    def midpoint(a, b):
        return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)

    p01, p12, p23 = midpoint(p0, p1), midpoint(p1, p2), midpoint(p2, p3)
    p012, p123 = midpoint(p01, p12), midpoint(p12, p23)
    center = midpoint(p012, p123)
    return (p0, p01, p012, center), (center, p123, p23, p3)


def _flatten_cubic_adaptive(p0, p1, p2, p3, tolerance_mm: float, max_depth: int):
    flatness = _bezier_flatness(p0, p1, p2, p3)
    if flatness <= tolerance_mm:
        return [p0, p3]
    if max_depth <= 0:
        raise ValueError(
            f"adaptive Bézier subdivision could not meet {tolerance_mm:g} mm tolerance"
        )
    left, right = _split_bezier_half(p0, p1, p2, p3)
    first = _flatten_cubic_adaptive(*left, tolerance_mm, max_depth - 1)
    second = _flatten_cubic_adaptive(*right, tolerance_mm, max_depth - 1)
    return first[:-1] + second


def _flatten_outline(
    anchors: list[dict[str, Any]],
    tolerance_mm: float = 0.02,
    max_depth: int = 16,
) -> list[tuple[float, float]]:
    if not math.isfinite(tolerance_mm) or tolerance_mm <= 0:
        raise ValueError("adaptive Bézier tolerance must be positive and finite")
    if not isinstance(max_depth, int) or isinstance(max_depth, bool) or max_depth < 0:
        raise ValueError("adaptive Bézier max_depth must be a non-negative integer")
    if not anchors:
        raise ValueError("outline requires at least one anchor")
    points: list[tuple[float, float]] = []
    for i, current in enumerate(anchors):
        nxt = anchors[(i + 1) % len(anchors)]
        p0 = (current["position"][1], current["position"][0])
        p1 = (current["outgoing_handle"][1], current["outgoing_handle"][0])
        p2 = (nxt["incoming_handle"][1], nxt["incoming_handle"][0])
        p3 = (nxt["position"][1], nxt["position"][0])
        flattened = _flatten_cubic_adaptive(p0, p1, p2, p3, tolerance_mm, max_depth)
        points.extend(flattened if i == 0 else flattened[1:])
    return points


def _orient(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(a, b, p, eps: float) -> bool:
    return (
        min(a[0], b[0]) - eps <= p[0] <= max(a[0], b[0]) + eps
        and min(a[1], b[1]) - eps <= p[1] <= max(a[1], b[1]) + eps
    )


def _orientation_roundoff(a, b, c) -> float:
    """Estimate floating-point error for one translated 2-D orientation test."""
    abx, aby = b[0] - a[0], b[1] - a[1]
    acx, acy = c[0] - a[0], c[1] - a[1]
    determinant_terms = abs(abx * acy) + abs(aby * acx)
    return 8.0 * math.ulp(1.0) * determinant_terms


def _coordinate_roundoff(*points) -> float:
    """Small bbox slack based on representable world-coordinate spacing."""
    magnitude = max((abs(value) for point in points for value in point), default=0.0)
    return max(1e-12, 8.0 * math.ulp(magnitude))


def _opposite_signs(first: float, second: float, first_eps: float, second_eps: float) -> bool:
    return (
        (first > first_eps and second < -second_eps)
        or (first < -first_eps and second > second_eps)
    )


def _segments_intersect(a, b, c, d) -> bool:
    # Do not scale geometric tolerances by segment length: for very long
    # segments that creates a large endpoint halo and false intersections.
    # Orientation tolerances instead bound arithmetic round-off in each
    # determinant; bbox slack reflects only the ULP of world coordinates.
    o1, o2 = _orient(a, b, c), _orient(a, b, d)
    o3, o4 = _orient(c, d, a), _orient(c, d, b)
    e1, e2 = _orientation_roundoff(a, b, c), _orientation_roundoff(a, b, d)
    e3, e4 = _orientation_roundoff(c, d, a), _orientation_roundoff(c, d, b)
    coordinate_eps = _coordinate_roundoff(a, b, c, d)
    if _opposite_signs(o1, o2, e1, e2) and _opposite_signs(o3, o4, e3, e4):
        return True
    if abs(o1) <= e1 and _on_segment(a, b, c, coordinate_eps):
        return True
    if abs(o2) <= e2 and _on_segment(a, b, d, coordinate_eps):
        return True
    if abs(o3) <= e3 and _on_segment(c, d, a, coordinate_eps):
        return True
    if abs(o4) <= e4 and _on_segment(c, d, b, coordinate_eps):
        return True
    return False


def _check_simple_loop(points: list[tuple[float, float]]) -> None:
    edge_count = len(points) - 1
    for i in range(edge_count):
        for j in range(i + 2, edge_count):
            if i == 0 and j == edge_count - 1:
                continue
            if _segments_intersect(points[i], points[i + 1], points[j], points[j + 1]):
                raise ValueError(f"outline self-intersection near sampled edges {i} and {j}")


def _check_adjacent_anchors(anchors: list[dict[str, Any]]) -> None:
    """Reject collapsed anchor spans before polyline intersection diagnostics."""
    positions = [
        _finite_pair(anchor.get("position"), f"anchor {anchor.get('id', index)} position")
        for index, anchor in enumerate(anchors)
    ]
    for index, current in enumerate(positions):
        following = positions[(index + 1) % len(positions)]
        if math.dist(current, following) <= 1e-9:
            raise ValueError(f"outline has adjacent coincident anchors at index {index}")


def _check_collinear_outline(points: list[tuple[float, float]]) -> None:
    """Classify a collapsed straight-line loop before edge-overlap diagnostics.

    A bow-tie can have zero signed area but is not collinear; it must still be
    reported by the self-intersection screen.
    """
    distinct = next((point for point in points[1:] if point != points[0]), None)
    if distinct is None:
        raise ValueError("outline has zero or numerically negligible planform area")
    # Base the tolerance on local extent, not absolute world coordinates.
    # Otherwise translating an unchanged outline far from the origin inflates
    # the threshold and can misclassify a small but valid planform as collinear.
    origin = points[0]
    direction = (distinct[0] - origin[0], distinct[1] - origin[1])
    extent = max(1.0, *(math.dist(origin, point) for point in points))
    tolerance = 1e-12 * extent * extent
    if all(
        abs(direction[0] * (point[1] - origin[1]) -
            direction[1] * (point[0] - origin[0])) <= tolerance
        for point in points
    ):
        raise ValueError("outline has zero or numerically negligible planform area")


def _check_nondegenerate_outline(points: list[tuple[float, float]]) -> None:
    """Reject zero-area loops after specific collapsed-span and crossing checks."""
    # The flattened closed loop includes its first point again at the end.
    origin_x, origin_y = points[0]
    local_points = [(x - origin_x, y - origin_y) for x, y in points]
    twice_area = sum(
        a[0] * b[1] - b[0] * a[1]
        for a, b in zip(local_points, local_points[1:])
    )
    extent = max(1.0, *(math.hypot(x, y) for x, y in local_points))
    if abs(twice_area) <= 1e-12 * extent * extent:
        raise ValueError("outline has zero or numerically negligible planform area")


def _width_at_longitudinal_x(points: list[tuple[float, float]], x_mm: float) -> float:
    intersections: list[float] = []
    for a, b in zip(points, points[1:]):
        x0, x1 = a[0], b[0]
        # Half-open intervals avoid counting a shared vertex twice.
        if (x0 <= x_mm < x1) or (x1 <= x_mm < x0):
            t = (x_mm - x0) / (x1 - x0)
            intersections.append(a[1] + t * (b[1] - a[1]))
    intersections.sort()
    unique: list[float] = []
    for y in intersections:
        if not unique or abs(y - unique[-1]) > 1e-5:
            unique.append(y)
    if len(unique) < 2:
        raise ValueError(
            f"outline must cross longitudinal station x={x_mm:.3f} mm at least twice"
        )
    return unique[-1] - unique[0]


def merge_outline_into_shape_document(
    outline_document: dict[str, Any],
    template_document: dict[str, Any],
) -> dict[str, Any]:
    """Return a validated Shape Document with the editor outline applied.

    The template supplies section-profile, rocker/stringer and mount defaults.
    Station positions are re-laid out proportionally and station widths are
    sampled from the outline. The existing section profiles are retained and
    clearly marked as template-derived; cached properties are invalidated.
    """
    if not isinstance(outline_document, dict):
        raise ValueError("outline document must be a JSON object")
    if outline_document.get("document_type") != "surfwing.outline":
        raise ValueError("document_type must be surfwing.outline")
    if outline_document.get("schema_version") != "0.2.0":
        raise ValueError("unsupported outline editor schema_version")
    if outline_document.get("units") != "mm" or outline_document.get("closed") is not True:
        raise ValueError("outline must be closed and expressed in millimetres")

    length_mm = _finite_number(outline_document.get("length_mm"), "length_mm")
    width_mm = _finite_number(outline_document.get("width_mm"), "width_mm")
    if length_mm <= 0 or width_mm <= 0:
        raise ValueError("outline length_mm and width_mm must be positive finite values")

    raw_anchors = outline_document.get("anchors")
    if not isinstance(raw_anchors, list) or len(raw_anchors) < 3:
        raise ValueError("outline requires at least three anchors")

    anchors: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for i, raw in enumerate(raw_anchors):
        if not isinstance(raw, dict):
            raise ValueError(f"anchor {i} must be an object")
        raw_id = raw.get("id")
        if not isinstance(raw_id, str):
            raise ValueError(f"anchor {i} id must be a non-empty string")
        source_id = raw_id.strip()
        if not source_id:
            raise ValueError(f"anchor {i} id must be a non-empty string")
        if source_id in seen_ids:
            raise ValueError(f"duplicate outline anchor id {source_id!r}")
        seen_ids.add(source_id)
        position = _finite_pair(raw.get("position"), f"anchor {source_id} position")
        incoming = _finite_pair(raw.get("incoming_handle"), f"anchor {source_id} incoming_handle")
        outgoing = _finite_pair(raw.get("outgoing_handle"), f"anchor {source_id} outgoing_handle")
        continuity = CONTINUITY.get(str(raw.get("continuity", "")))
        if continuity is None:
            raise ValueError(f"anchor {source_id} has unsupported continuity mode")
        stable_id = "outline-anchor-" + str(uuid.uuid5(uuid.NAMESPACE_URL, "surfwing-outline:" + source_id))
        # Editor XY = (transverse, longitudinal); schema XY = (longitudinal, transverse).
        anchors.append({
            "id": stable_id,
            "position": [position[1], position[0]],
            "incoming_handle": [incoming[1], incoming[0]],
            "outgoing_handle": [outgoing[1], outgoing[0]],
            "continuity": continuity,
        })

    if len(anchors) < 3:
        raise ValueError("outline requires at least three valid anchors")
    # Use the same bounded adaptive tolerance as the editor; fail closed if it cannot be met.
    polyline = _flatten_outline(raw_anchors, tolerance_mm=0.02, max_depth=16)
    # Preserve actionable validation order: collapsed anchors first, then
    # crossings (including zero-net-area bow-ties), then residual zero area.
    _check_adjacent_anchors(raw_anchors)
    _check_collinear_outline(polyline)
    _check_simple_loop(polyline)
    _check_nondegenerate_outline(polyline)

    result = copy.deepcopy(template_document)
    board = result.get("board")
    if not isinstance(board, dict):
        raise ValueError("template must contain a board object")
    outline_curve_id = board.get("outline_curve_id")
    curves = result.get("curves")
    if not isinstance(curves, list):
        raise ValueError("template must contain a curves array")
    outline_curve = next((c for c in curves if c.get("id") == outline_curve_id), None)
    if outline_curve is None:
        raise ValueError("template board outline_curve_id does not resolve to a curve")

    outline_curve.update({
        "role": "outline_xy",
        "dimension": 2,
        "closed": True,
        "anchors": anchors,
        "revision": int(outline_curve.get("revision", 0)) + 1,
    })

    stations = board.get("stations")
    if not isinstance(stations, list) or len(stations) < 2:
        raise ValueError("template board must contain at least two section stations")
    old_span = max(abs(float(s.get("x_mm", 0))) for s in stations)
    if old_span <= 0:
        raise ValueError("template stations do not define a longitudinal span")
    # Keep section stations almost at the outline extrema. A zero-width tip is
    # not representable by BoardCrossSection yet, so use a small 1 mm inset
    # (scaled down for very short boards) rather than truncating the loft to the
    # template's original 75% half-span.
    tip_inset_mm = min(1.0, length_mm * 0.01)
    new_station_span = length_mm / 2.0 - tip_inset_mm
    if new_station_span <= 0:
        raise ValueError("outline length is too short for positive tip-inset stations")
    station_scale = new_station_span / old_span
    guide_scale = (length_mm / 2.0) / old_span

    frames = {frame.get("id"): frame for frame in result.get("frames", [])}
    for station in stations:
        new_x = float(station["x_mm"]) * station_scale
        station["x_mm"] = new_x
        station["width_mm"] = _width_at_longitudinal_x(polyline, new_x)
        frame = frames.get(station.get("frame_id"))
        if frame is None:
            raise ValueError(f"station {station.get('id')} references a missing frame")
        frame["origin_mm"][0] = new_x
        frame["origin_mm"][2] = float(station.get("bottom_z_mm", frame["origin_mm"][2]))

    # Stretch rocker/stringer guides to the full new board length; their Z design
    # values are kept because this UI edits planform only.
    for guide_id in (board.get("rocker_curve_id"), board.get("stringer_curve_id")):
        if not guide_id:
            continue
        guide = next((c for c in curves if c.get("id") == guide_id), None)
        if guide is None:
            raise ValueError(f"template references missing guide curve {guide_id}")
        for anchor in guide.get("anchors", []):
            for field in ("position", "incoming_handle", "outgoing_handle"):
                anchor[field][0] = float(anchor[field][0]) * guide_scale

    rail = board.setdefault("rail_definition", {})
    boundary_ids = list(rail.get("boundary_curve_ids", []))
    if outline_curve_id not in boundary_ids:
        boundary_ids.append(outline_curve_id)
    rail["boundary_curve_ids"] = boundary_ids

    # End-condition labels in the starter template do not necessarily describe
    # the edited outline; retain the outline as the authoritative custom boundary.
    board["nose"] = {
        "shape_family": "custom",
        "boundary_curve_id": None,
        "parameters": {
            "source_curve_id": outline_curve_id,
            "boundary_role": "nose",
            "status": "not_extracted",
        },
    }
    board["tail"] = {
        "shape_family": "custom",
        "boundary_curve_id": None,
        "parameters": {
            "source_curve_id": outline_curve_id,
            "boundary_role": "tail",
            "status": "not_extracted",
        },
    }

    result["name"] = str(outline_document.get("name") or result.get("name") or "Wingfoil board")
    derived = result.setdefault("derived", {})
    derived["source_revision"] = None
    derived["properties"] = []
    derived["validation"] = [{
        "code": "OUTLINE_EDITOR_IMPORT",
        "message": (
            "Planform imported from the standalone outline editor. Station widths were sampled "
            "from the new outline; rocker/stringer Z values and transverse section profiles remain "
            "template-derived and require review before 3D/CAM use. Nose/tail boundary curves are "
            "not extracted; custom end-condition records carry source/role metadata only. The analytic loft's end stations "
            "are inset 1 mm (or 1% for boards shorter than 100 mm) because zero-width tips are not "
            "supported; tip thickness remains template-derived."
        ),
        "severity": "warning",
        "entity_id": outline_curve_id,
    }]

    validate_shape_document(result)
    migrated = migrate_document_0_1_to_0_2(result)

    # Explicit records exported by newer outline editors take precedence over
    # conservative geometric inference. Keep the legacy path unchanged when
    # the field is absent, and translate references using the same stable IDs
    # assigned above rather than relying on anchor-array positions.
    if "mirror_constraints" in outline_document:
        from src.domain.editor_mirror_constraints import apply_editor_mirror_constraints

        editor_anchor_ids = {
            raw["id"]: "outline-anchor-" + str(
                uuid.uuid5(uuid.NAMESPACE_URL, "surfwing-outline:" + raw["id"])
            )
            for raw in raw_anchors
        }
        migrated = apply_editor_mirror_constraints(
            migrated,
            outline_document["mirror_constraints"],
            editor_anchor_ids,
            outline_curve_id,
        )
    return migrated


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Convert SurfWing outline-editor JSON into a validated Shape Document v0.2.0."
    )
    parser.add_argument("outline_json", type=Path, help="JSON exported by the browser outline editor")
    parser.add_argument("--template", type=Path,
                        default=Path("examples/domain/wingfoil-board-0.1.json"),
                        help="Shape Document template with station and section defaults")
    parser.add_argument("--output", type=Path, required=True, help="output Shape Document JSON path")
    args = parser.parse_args()

    outline = json.loads(args.outline_json.read_text(encoding="utf-8"))
    template = json.loads(args.template.read_text(encoding="utf-8"))
    document = merge_outline_into_shape_document(outline, template)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(dumps_document(document), encoding="utf-8")
    print(f"Validated Shape Document written to {args.output}")


if __name__ == "__main__":
    main()
