import copy
import json
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

from src.domain.outline_editor_adapter import merge_outline_into_shape_document, _segments_intersect, _check_collinear_outline, _check_nondegenerate_outline
from src.board.document_loft import generate_board_mesh_from_document
from src.domain.shape_document import validate_shape_document, dumps_document, loads_document

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = json.loads((ROOT / "examples/domain/wingfoil-board-0.1.json").read_text(encoding="utf-8"))


def outline_fixture():
    return {
        "document_type": "surfwing.outline",
        "schema_version": "0.2.0",
        "name": "Editor test board 1600 x 520",
        "units": "mm",
        "closed": True,
        "length_mm": 1600,
        "width_mm": 520,
        "anchors": [
            {"id": "nose", "position": [0, -800], "incoming_handle": [0, -800], "outgoing_handle": [0, -800], "continuity": "corner"},
            {"id": "starboard-beam", "position": [260, 0], "incoming_handle": [260, -500], "outgoing_handle": [260, 500], "continuity": "symmetric"},
            {"id": "tail", "position": [0, 800], "incoming_handle": [140, 800], "outgoing_handle": [-140, 800], "continuity": "symmetric"},
            {"id": "port-beam", "position": [-260, 0], "incoming_handle": [-260, 500], "outgoing_handle": [-260, -500], "continuity": "symmetric"}
        ]
    }


class OutlineEditorAdapterTests(unittest.TestCase):


    def test_collinear_control_point_overshoot_is_not_mistaken_for_a_flat_chord(self):
        from src.domain.outline_editor_adapter import _flatten_cubic_adaptive

        # All controls lie on the chord's infinite line, but the curve doubles
        # back far beyond the endpoint. Perpendicular line distance alone is 0.
        points = _flatten_cubic_adaptive(
            (0.0, 0.0), (100.0, 0.0), (-100.0, 0.0), (1.0, 0.0),
            tolerance_mm=0.02, max_depth=16,
        )
        self.assertGreater(len(points), 2)
        self.assertGreater(max(p[0] for p in points), 1.0)
        self.assertLess(min(p[0] for p in points), 0.0)
        self.assertEqual(points[0], (0.0, 0.0))
        self.assertEqual(points[-1], (1.0, 0.0))

    def test_adapter_flattening_is_adaptive_and_preserves_segment_endpoints(self):
        from src.domain.outline_editor_adapter import _flatten_cubic_adaptive

        p0, p1, p2, p3 = (0.0, 0.0), (0.0, 100.0), (100.0, 100.0), (100.0, 0.0)
        coarse = _flatten_cubic_adaptive(p0, p1, p2, p3, 1.0, 16)
        fine = _flatten_cubic_adaptive(p0, p1, p2, p3, 0.02, 16)
        self.assertGreater(len(fine), len(coarse))
        self.assertEqual(fine[0], p0)
        self.assertEqual(fine[-1], p3)
        self.assertEqual(coarse[0], p0)
        self.assertEqual(coarse[-1], p3)

    def test_adapter_adaptive_flattening_fails_closed_at_depth_limit(self):
        from src.domain.outline_editor_adapter import _flatten_cubic_adaptive

        with self.assertRaisesRegex(ValueError, "could not meet"):
            _flatten_cubic_adaptive(
                (0.0, 0.0), (0.0, 100.0), (100.0, 100.0), (100.0, 0.0),
                tolerance_mm=0.001, max_depth=0,
            )

    def test_segment_intersection_uses_length_tolerance_for_bounding_boxes(self):
        # A long segment must not treat a point 0.5 micrometres beyond its
        # endpoint as touching merely because orientation tolerance is mm^2.
        self.assertFalse(
            _segments_intersect(
                (0.0, 0.0), (1000.0, 0.0),
                (1000.0005, 0.0), (1000.0005, 1.0),
            )
        )
        # Exact endpoint contact remains an intersection.
        self.assertTrue(
            _segments_intersect(
                (0.0, 0.0), (1000.0, 0.0),
                (1000.0, 0.0), (1000.0, 1.0),
            )
        )

    def test_builds_schema_valid_shape_document_and_maps_editor_axes(self):
        outline = outline_fixture()
        base = copy.deepcopy(TEMPLATE)
        document = merge_outline_into_shape_document(outline, base)
        validate_shape_document(document)
        curve_id = document["board"]["outline_curve_id"]
        curve = next(c for c in document["curves"] if c["id"] == curve_id)
        self.assertEqual(curve["revision"], 1)
        self.assertEqual(curve["role"], "outline_xy")
        self.assertEqual(len(curve["anchors"]), 4)
        self.assertEqual(curve["anchors"][0]["position"], [-800.0, 0.0])
        self.assertEqual(curve["anchors"][1]["continuity"], "symmetric")
        self.assertEqual(document["name"], outline["name"])
        nose, tail = document["board"]["nose"], document["board"]["tail"]
        self.assertEqual(nose["shape_family"], "custom")
        self.assertEqual(tail["shape_family"], "custom")
        self.assertIsNone(nose["boundary_curve_id"])
        self.assertIsNone(tail["boundary_curve_id"])
        self.assertEqual(nose["parameters"]["boundary_role"], "nose")
        self.assertEqual(tail["parameters"]["boundary_role"], "tail")
        self.assertEqual(nose["parameters"]["status"], "not_extracted")
        self.assertEqual(tail["parameters"]["status"], "not_extracted")
        self.assertEqual(nose["parameters"]["source_curve_id"], curve_id)
        self.assertEqual(tail["parameters"]["source_curve_id"], curve_id)
        self.assertEqual(document["derived"]["properties"], [])
        self.assertEqual(document["derived"]["source_revision"], None)
        self.assertIn("template-derived", document["derived"]["validation"][0]["message"])

    def test_station_widths_are_sampled_and_section_frames_follow_station_x(self):
        document = merge_outline_into_shape_document(outline_fixture(), copy.deepcopy(TEMPLATE))
        stations = document["board"]["stations"]
        for actual, expected in zip([s["x_mm"] for s in stations], [-799.0, -399.5, 0.0, 399.5, 799.0]):
            self.assertAlmostEqual(actual, expected, places=9)
        self.assertTrue(all(s["width_mm"] > 0 for s in stations))
        self.assertAlmostEqual(stations[2]["width_mm"], 520.0, delta=0.5)
        frames = {f["id"]: f for f in document["frames"]}
        for station in stations:
            frame = frames[station["frame_id"]]
            self.assertAlmostEqual(frame["origin_mm"][0], station["x_mm"])
            self.assertAlmostEqual(frame["origin_mm"][2], station["bottom_z_mm"])


    def test_outline_adapter_output_feeds_closed_analytic_loft_near_full_length(self):
        document = merge_outline_into_shape_document(outline_fixture(), copy.deepcopy(TEMPLATE))
        mesh = generate_board_mesh_from_document(document, lateral_samples=24)
        self.assertTrue(mesh.is_watertight)
        self.assertGreater(mesh.signed_volume_mm3(), 0)
        xs = [vertex[0] for vertex in mesh.vertices]
        # The analytic section mesh is inset 1 mm from each planform tip
        # because zero-width transverse sections are not yet supported.
        self.assertAlmostEqual(min(xs), -799.0, places=6)
        self.assertAlmostEqual(max(xs), 799.0, places=6)
        self.assertLessEqual(1600.0 - (max(xs) - min(xs)), 2.0)
        self.assertTrue(all(station["width_mm"] > 0 for station in document["board"]["stations"]))

    def test_rocker_and_stringer_guides_scale_to_new_length(self):
        document = merge_outline_into_shape_document(outline_fixture(), copy.deepcopy(TEMPLATE))
        for curve_id in (document["board"]["rocker_curve_id"], document["board"]["stringer_curve_id"]):
            curve = next(c for c in document["curves"] if c["id"] == curve_id)
            xs = [a["position"][0] for a in curve["anchors"]]
            self.assertEqual(min(xs), -800.0)
            self.assertEqual(max(xs), 800.0)

    def test_input_template_and_outline_are_not_mutated(self):
        outline = outline_fixture()
        base = copy.deepcopy(TEMPLATE)
        before_outline = copy.deepcopy(outline)
        before_template = copy.deepcopy(base)
        merge_outline_into_shape_document(outline, base)
        self.assertEqual(outline, before_outline)
        self.assertEqual(base, before_template)

    def test_adjacent_coincident_anchors_are_rejected(self):
        outline = outline_fixture()
        outline["anchors"][1]["position"] = list(outline["anchors"][0]["position"])
        with self.assertRaisesRegex(ValueError, "adjacent coincident anchors"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

    def test_collinear_zero_area_outline_is_rejected(self):
        outline = outline_fixture()
        positions = [(-200.0, -800.0), (200.0, -200.0), (-100.0, 300.0), (150.0, 800.0)]
        outline["anchors"] = [
            {
                "id": f"line-{index}",
                "position": [x, y],
                "incoming_handle": [x, y],
                "outgoing_handle": [x, y],
                "continuity": "corner",
            }
            for index, (x, y) in enumerate(positions)
        ]
        # All points and handles lie on y = 2.4*x +  -320.
        for anchor in outline["anchors"]:
            x, y = anchor["position"]
            anchor["position"][1] = 2.4 * x - 320.0
            anchor["incoming_handle"] = list(anchor["position"])
            anchor["outgoing_handle"] = list(anchor["position"])
        with self.assertRaisesRegex(ValueError, "zero or numerically negligible planform area"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

    def test_self_intersecting_outline_is_rejected(self):
        outline = outline_fixture()
        outline["anchors"] = [
            {"id": "p1", "position": [-100, -100], "incoming_handle": [-100, -100], "outgoing_handle": [-100, -100], "continuity": "corner"},
            {"id": "p2", "position": [100, 100], "incoming_handle": [100, 100], "outgoing_handle": [100, 100], "continuity": "corner"},
            {"id": "p3", "position": [-100, 100], "incoming_handle": [-100, 100], "outgoing_handle": [-100, 100], "continuity": "corner"},
            {"id": "p4", "position": [100, -100], "incoming_handle": [100, -100], "outgoing_handle": [100, -100], "continuity": "corner"}
        ]
        with self.assertRaisesRegex(ValueError, "self-intersection"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))


    def test_cli_writes_schema_valid_shape_document(self):
        outline_path = None
        output_path = None
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            outline_path = temp / "editor outline.json"
            output_path = temp / "converted shape.json"
            outline_path.write_text(json.dumps(outline_fixture()), encoding="utf-8")
            completed = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "src.domain.outline_editor_adapter",
                    str(outline_path),
                    "--template",
                    str(ROOT / "examples/domain/wingfoil-board-0.1.json"),
                    "--output",
                    str(output_path),
                ],
                cwd=ROOT,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stderr)
            self.assertTrue(output_path.is_file())
            converted = json.loads(output_path.read_text(encoding="utf-8"))
            validate_shape_document(converted)
            self.assertEqual(converted["board"]["outline_curve_id"], "curve-outline")
            self.assertEqual(converted["board"]["stations"][2]["width_mm"], 520.0)
            self.assertIn("Validated Shape Document", completed.stdout)

    def test_boolean_and_string_values_are_rejected_as_json_numbers(self):
        outline = outline_fixture()
        outline["length_mm"] = True
        with self.assertRaisesRegex(ValueError, "length_mm must be a JSON number"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

        outline = outline_fixture()
        outline["width_mm"] = "520"
        with self.assertRaisesRegex(ValueError, "width_mm must be a JSON number"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

        outline = outline_fixture()
        outline["anchors"][1]["position"][0] = False
        with self.assertRaisesRegex(ValueError, r"position\[0\] must be a JSON number"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

    def test_integer_overflow_is_rejected_as_a_value_error(self):
        outline = outline_fixture()
        outline["length_mm"] = 10 ** 10000
        with self.assertRaisesRegex(ValueError, "outside the supported numeric range"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

        outline = outline_fixture()
        outline["anchors"][1]["position"][0] = 10 ** 10000
        with self.assertRaisesRegex(ValueError, "outside the supported numeric range"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

    def test_duplicate_anchor_ids_and_non_finite_coordinates_are_rejected(self):
        outline = outline_fixture()
        outline["anchors"][1]["id"] = outline["anchors"][0]["id"]
        with self.assertRaisesRegex(ValueError, "duplicate"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))
        outline = outline_fixture()
        outline["anchors"][1]["position"][0] = float("nan")
        with self.assertRaisesRegex(ValueError, "non-finite"):
            merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

    def test_anchor_ids_must_be_non_empty_strings(self):
        for invalid_id in (None, 17, True, "", "   "):
            outline = outline_fixture()
            outline["anchors"][1]["id"] = invalid_id
            with self.subTest(invalid_id=invalid_id):
                with self.assertRaisesRegex(ValueError, "id must be a non-empty string"):
                    merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))


    def test_segment_intersection_classification_is_invariant_under_large_translation(self):
        offset = 1_000_000_000.0
        # A proper crossing must remain a crossing after a large world-coordinate
        # translation; a separated parallel pair must remain disjoint.
        crossing_a = ((offset, offset), (offset + 1000.0, offset + 1000.0))
        crossing_b = ((offset, offset + 1000.0), (offset + 1000.0, offset))
        self.assertTrue(_segments_intersect(*crossing_a, *crossing_b))

        parallel_a = ((offset, offset), (offset + 1000.0, offset))
        parallel_b = ((offset, offset + 0.01), (offset + 1000.0, offset + 0.01))
        self.assertFalse(_segments_intersect(*parallel_a, *parallel_b))

    def test_long_segments_do_not_create_length_scaled_endpoint_halos(self):
        # A previous 1e-9 * segment_length bbox tolerance became 1 mm for
        # 1,000 km segments, falsely treating a 0.5 mm gap as endpoint contact.
        self.assertFalse(
            _segments_intersect(
                (0.0, 0.0), (1_000_000_000.0, 0.0),
                (1_000_000_000.5, 0.0), (1_000_000_000.5, 1.0),
            )
        )
        self.assertTrue(
            _segments_intersect(
                (0.0, 0.0), (1_000_000_000.0, 0.0),
                (1_000_000_000.0, 0.0), (1_000_000_000.0, 1.0),
            )
        )

    def test_segment_intersection_is_invariant_under_endpoint_order_and_segment_order(self):
        offset = 1_000_000_000.0
        cases = [
            (
                ((offset, offset), (offset + 1000.0, offset + 1000.0)),
                ((offset, offset + 1000.0), (offset + 1000.0, offset)),
                True,
            ),
            (((0.0, 0.0), (10.0, 0.0)), ((10.0, 0.0), (10.0, 10.0)), True),
            (((0.0, 0.0), (10.0, 0.0)), ((5.0, 0.0), (15.0, 0.0)), True),
            (
                ((0.0, 0.0), (1_000_000_000.0, 0.0)),
                ((1_000_000_000.5, 0.0), (1_000_000_000.5, 1.0)),
                False,
            ),
            (
                ((offset, offset), (offset + 1000.0, offset)),
                ((offset, offset + 0.01), (offset + 1000.0, offset + 0.01)),
                False,
            ),
        ]
        for first, second, expected in cases:
            a, b = first
            c, d = second
            variants = (
                (a, b, c, d), (b, a, c, d),
                (a, b, d, c), (b, a, d, c),
                (c, d, a, b), (d, c, a, b),
                (c, d, b, a), (d, c, b, a),
            )
            for variant in variants:
                with self.subTest(expected=expected, segments=variant):
                    self.assertIs(_segments_intersect(*variant), expected)

    def test_collinearity_check_is_invariant_under_large_translation(self):
        # A non-degenerate 400 x 1600 mm rectangle remains non-collinear after
        # translation. Absolute-coordinate-scaled tolerances used to reject it.
        offset = 1_000_000_000.0
        points = [
            (offset, offset),
            (offset + 400.0, offset),
            (offset + 400.0, offset + 1600.0),
            (offset, offset + 1600.0),
            (offset, offset),
        ]
        _check_collinear_outline(points)

        translated_line = [
            (offset, offset),
            (offset + 100.0, offset + 400.0),
            (offset + 200.0, offset + 800.0),
            (offset + 300.0, offset + 1200.0),
        ]
        with self.assertRaisesRegex(ValueError, "zero or numerically negligible planform area"):
            _check_collinear_outline(translated_line)


    def test_area_check_is_invariant_under_large_translation(self):
        offset = 1_000_000_000.0
        rectangle = [
            (offset, offset),
            (offset + 400.0, offset),
            (offset + 400.0, offset + 1600.0),
            (offset, offset + 1600.0),
            (offset, offset),
        ]
        _check_nondegenerate_outline(rectangle)

        collapsed = [
            (offset, offset),
            (offset + 100.0, offset + 400.0),
            (offset + 200.0, offset + 800.0),
            (offset + 300.0, offset + 1200.0),
            (offset, offset),
        ]
        with self.assertRaisesRegex(ValueError, "zero or numerically negligible planform area"):
            _check_nondegenerate_outline(collapsed)


    def test_segment_intersection_handles_zero_length_segments_symmetrically(self):
        # A collapsed segment is a point: it intersects a segment only when
        # that point lies on the other segment, including exact endpoints.
        cases = [
            (((5.0, 0.0), (5.0, 0.0)), ((0.0, 0.0), (10.0, 0.0)), True),
            (((10.0, 0.0), (10.0, 0.0)), ((0.0, 0.0), (10.0, 0.0)), True),
            (((5.0, 0.01), (5.0, 0.01)), ((0.0, 0.0), (10.0, 0.0)), False),
            (((2.0, 3.0), (2.0, 3.0)), ((2.0, 3.0), (2.0, 3.0)), True),
            (((2.0, 3.0), (2.0, 3.0)), ((2.0, 3.01), (2.0, 3.01)), False),
        ]
        for first, second, expected in cases:
            a, b = first
            c, d = second
            variants = (
                (a, b, c, d),
                (b, a, c, d),
                (a, b, d, c),
                (c, d, a, b),
                (d, c, b, a),
            )
            for variant in variants:
                with self.subTest(expected=expected, segments=variant):
                    self.assertIs(_segments_intersect(*variant), expected)



if __name__ == "__main__":
    unittest.main()
