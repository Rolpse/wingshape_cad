import json
import math
import tempfile
import unittest
from pathlib import Path

from src.board.longitudinal import LongitudinalProfile, LongitudinalProfilePoint
from src.board.geometry import (
    BoardDefinition, BoardMesh, BoardStation, default_board_definition, generate_board_mesh, load_board_definition,
)


class BoardGeometryTests(unittest.TestCase):
    def test_default_mesh_is_closed_and_has_positive_volume(self):
        mesh = generate_board_mesh(default_board_definition())
        self.assertTrue(mesh.is_watertight)
        self.assertGreater(mesh.volume_litres, 0)
        self.assertGreater(len(mesh.faces), 1000)

    def test_default_envelope_matches_control_points(self):
        definition = default_board_definition()
        mesh = generate_board_mesh(definition)
        xs = [v[0] for v in mesh.vertices]
        ys = [v[1] for v in mesh.vertices]
        self.assertAlmostEqual(max(xs)-min(xs), 1600.0)
        self.assertAlmostEqual(max(ys)-min(ys), 520.0, places=5)

    def test_volume_is_stable_under_sampling_refinement(self):
        definition = default_board_definition()
        coarse = BoardDefinition(definition.name, definition.stations, 48, 8)
        fine = BoardDefinition(definition.name, definition.stations, 96, 16)
        coarse_volume = generate_board_mesh(coarse).volume_litres
        fine_volume = generate_board_mesh(fine).volume_litres
        self.assertLess(abs(fine_volume-coarse_volume) / fine_volume, 0.02)

    def test_deck_crown_changes_geometry_volume(self):
        definition = default_board_definition()
        stations = tuple(BoardStation(
            s.x_mm, s.width_mm, s.thickness_mm, s.bottom_z_mm,
            s.deck_crown_mm + 2.0, s.bottom_concave_mm
        ) for s in definition.stations)
        raised = BoardDefinition(definition.name, stations, 48, 8)
        base_volume = generate_board_mesh(BoardDefinition(
            definition.name, definition.stations, 48, 8)).volume_litres
        raised_volume = generate_board_mesh(raised).volume_litres
        self.assertGreater(raised_volume, base_volume)

    def test_rocker_profile_offsets_mesh_stations_and_caps(self):
        default = default_board_definition()
        base = BoardDefinition(default.name, default.stations, 48, 8)
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 0.0, 0.0),
            LongitudinalProfilePoint(0.0, 12.0, 0.0),
            LongitudinalProfilePoint(800.0, 0.0, 0.0),
        ))
        raised = BoardDefinition(
            base.name, base.stations, 48, 8, rocker_profile=profile
        )
        mesh = generate_board_mesh(raised)
        # Every mesh ring is generated at the station's baseline Z plus the
        # exact profile value; measure the worst sampled centreline deviation.
        ring_count = len(mesh.vertices) - 2
        n = raised.perimeter_samples
        errors = []
        base_mesh = generate_board_mesh(base)
        for ring in range(ring_count // n):
            vertex = mesh.vertices[ring * n]
            station_x = vertex[0]
            expected_offset = profile.evaluate(station_x)
            # Recover the sampled baseline using the corresponding no-profile
            # mesh ring at the same longitudinal sample index.
            base_vertex = base_mesh.vertices[ring * n]
            errors.append(abs((vertex[2] - base_vertex[2]) - expected_offset))
        self.assertLess(max(errors), 1e-8)
        self.assertTrue(mesh.is_watertight)
        self.assertGreater(mesh.volume_litres, 0)

    def test_rocker_displacement_matches_profile_at_every_mesh_vertex(self):
        default = default_board_definition()
        base = BoardDefinition(default.name, default.stations, 48, 8)
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 7.5, -0.01),
            LongitudinalProfilePoint(-250.0, 18.0, 0.025),
            LongitudinalProfilePoint(300.0, 4.0, -0.012),
            LongitudinalProfilePoint(800.0, 11.0, 0.0),
        ))
        raised = BoardDefinition(
            base.name, base.stations, 48, 8, rocker_profile=profile
        )
        baseline_mesh = generate_board_mesh(base)
        rocker_mesh = generate_board_mesh(raised)
        self.assertEqual(len(baseline_mesh.vertices), len(rocker_mesh.vertices))

        deviations = []
        for baseline, actual in zip(baseline_mesh.vertices, rocker_mesh.vertices):
            self.assertAlmostEqual(actual[0], baseline[0], places=10)
            self.assertAlmostEqual(actual[1], baseline[1], places=10)
            expected_dz = profile.evaluate(actual[0])
            deviations.append(abs((actual[2] - baseline[2]) - expected_dz))

        # Includes every perimeter vertex and both cap-centre vertices.
        self.assertLessEqual(max(deviations), 1e-8)
        self.assertTrue(rocker_mesh.is_watertight)
        self.assertGreater(rocker_mesh.volume_litres, 0)

        # The longitudinal offset must not break transverse symmetry.
        n = raised.perimeter_samples
        ring_count = (len(rocker_mesh.vertices) - 2) // n
        for ring in range(ring_count):
            vertices = rocker_mesh.vertices[ring * n:(ring + 1) * n]
            for left, right in zip(vertices[1:n // 2], reversed(vertices[n // 2 + 1:])):
                self.assertAlmostEqual(left[1], -right[1], places=8)
                self.assertAlmostEqual(left[2], right[2], places=8)

    def test_adaptive_rocker_sampling_adds_mesh_stations(self):
        default = default_board_definition()
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 0.0, 0.0),
            LongitudinalProfilePoint(0.0, 60.0, 0.0),
            LongitudinalProfilePoint(800.0, 0.0, 0.0),
        ))
        fixed = BoardDefinition(
            default.name, default.stations, 48, 4, rocker_profile=profile
        )
        adaptive = BoardDefinition(
            default.name, default.stations, 48, 4,
            rocker_profile=profile, rocker_max_deviation_mm=0.2
        )
        fixed_mesh = generate_board_mesh(fixed)
        adaptive_mesh = generate_board_mesh(adaptive)

        self.assertGreater(len(adaptive_mesh.vertices), len(fixed_mesh.vertices))
        self.assertTrue(adaptive_mesh.is_watertight)
        self.assertGreater(adaptive_mesh.volume_litres, 0.0)
        self.assertTrue(all(
            all(math.isfinite(value) for value in vertex)
            for vertex in adaptive_mesh.vertices
        ))

    def test_adaptive_rocker_tolerance_requires_profile_and_positive_value(self):
        default = default_board_definition()
        with self.assertRaisesRegex(ValueError, "requires a rocker_profile"):
            BoardDefinition(
                default.name, default.stations, rocker_max_deviation_mm=0.2
            )
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 0.0, 0.0),
            LongitudinalProfilePoint(800.0, 0.0, 0.0),
        ))
        for tolerance in (0.0, -0.1, float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "finite and positive"):
                BoardDefinition(
                    default.name, default.stations,
                    rocker_profile=profile, rocker_max_deviation_mm=tolerance
                )

    def test_rocker_profile_must_cover_board_domain(self):
        base = default_board_definition()
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-700.0, 0.0, 0.0),
            LongitudinalProfilePoint(700.0, 0.0, 0.0),
        ))
        with self.assertRaisesRegex(ValueError, "cover"):
            BoardDefinition(base.name, base.stations, rocker_profile=profile)

    def test_json_rocker_profile_round_trip_loads_into_mesh(self):
        payload = {
            "name": "rocker-json",
            "stations": [
                {"x_mm": -100, "width_mm": 0, "thickness_mm": 20},
                {"x_mm": 0, "width_mm": 100, "thickness_mm": 20},
                {"x_mm": 100, "width_mm": 0, "thickness_mm": 20},
            ],
            "rocker_profile": [
                {"x_mm": -100, "z_mm": 0, "dz_dx": 0},
                {"x_mm": 0, "z_mm": 8, "dz_dx": 0},
                {"x_mm": 100, "z_mm": 0, "dz_dx": 0},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "board.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            definition = load_board_definition(path)
            mesh = generate_board_mesh(definition)
        self.assertTrue(mesh.is_watertight)
        self.assertAlmostEqual(definition.rocker_profile.evaluate(0), 8.0)

    def test_mesh_exports_obj_and_binary_stl(self):
        mesh = generate_board_mesh(default_board_definition())
        with tempfile.TemporaryDirectory() as directory:
            obj = Path(directory) / "board.obj"
            stl = Path(directory) / "board.stl"
            mesh.write_obj(obj)
            mesh.write_stl(stl)
            self.assertTrue(obj.read_text().startswith("# SurfWing CAD"))
            self.assertEqual(stl.stat().st_size, 84 + 50 * len(mesh.faces))

    def test_json_definition_loads_and_generates(self):
        payload = {
            "name": "small",
            "stations": [
                {"x_mm": -100, "width_mm": 0, "thickness_mm": 20},
                {"x_mm": 0, "width_mm": 100, "thickness_mm": 20},
                {"x_mm": 100, "width_mm": 0, "thickness_mm": 20},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "board.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            definition = load_board_definition(path)
            mesh = generate_board_mesh(definition)
            self.assertEqual(definition.name, "small")
            self.assertTrue(mesh.is_watertight)

    def test_json_unknown_fields_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "board.json"
            path.write_text('{"stations": [], "magic": true}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_board_definition(path)

    def test_sampling_counts_must_be_integers_not_booleans(self):
        default = default_board_definition()
        for perimeter, longitudinal in (
            (12.5, 4), (True, 4), (48, 1.5), (48, True),
        ):
            with self.subTest(perimeter=perimeter, longitudinal=longitudinal):
                with self.assertRaisesRegex(ValueError, "integer"):
                    BoardDefinition(
                        default.name, default.stations,
                        perimeter_samples=perimeter,
                        longitudinal_samples_per_interval=longitudinal,
                    )

    def test_json_sampling_counts_reject_fractional_and_boolean_values(self):
        default = default_board_definition()
        base_payload = {
            "stations": [
                {"x_mm": station.x_mm, "width_mm": station.width_mm,
                 "thickness_mm": station.thickness_mm}
                for station in default.stations
            ],
        }
        invalid_values = (12.5, True)
        for field in ("perimeter_samples", "longitudinal_samples_per_interval"):
            for value in invalid_values:
                with self.subTest(field=field, value=value):
                    payload = dict(base_payload)
                    payload[field] = value
                    with tempfile.TemporaryDirectory() as directory:
                        path = Path(directory) / "board.json"
                        path.write_text(json.dumps(payload), encoding="utf-8")
                        with self.assertRaisesRegex(ValueError, f"{field} must be an integer"):
                            load_board_definition(path)

    def test_invalid_station_order_rejected(self):
        with self.assertRaises(ValueError):
            BoardDefinition("bad", (
                BoardStation(-1, 0, 10), BoardStation(1, 20, 10),
                BoardStation(0, 0, 10),
            ))

    def test_nonzero_tip_width_rejected(self):
        with self.assertRaises(ValueError):
            BoardDefinition("bad", (
                BoardStation(-1, 1, 10), BoardStation(0, 20, 10),
                BoardStation(1, 0, 10),
            ))

    def test_rocker_mesh_ring_secants_match_analytic_local_slope(self):
        default = default_board_definition()
        base = BoardDefinition(default.name, default.stations, 48, 16)
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 7.5, -0.01),
            LongitudinalProfilePoint(-250.0, 18.0, 0.025),
            LongitudinalProfilePoint(300.0, 4.0, -0.012),
            LongitudinalProfilePoint(800.0, 11.0, 0.0),
        ))
        raised = BoardDefinition(
            base.name, base.stations, 48, 16, rocker_profile=profile
        )
        baseline_mesh = generate_board_mesh(base)
        rocker_mesh = generate_board_mesh(raised)
        n = raised.perimeter_samples
        ring_count = (len(rocker_mesh.vertices) - 2) // n
        slope_errors = []
        for ring in range(ring_count - 1):
            a = rocker_mesh.vertices[ring * n]
            b = rocker_mesh.vertices[(ring + 1) * n]
            base_a = baseline_mesh.vertices[ring * n]
            base_b = baseline_mesh.vertices[(ring + 1) * n]
            dx = b[0] - a[0]
            self.assertGreater(dx, 0.0)
            measured_slope = ((b[2] - base_b[2]) - (a[2] - base_a[2])) / dx
            midpoint_x = (a[0] + b[0]) / 2.0
            slope_errors.append(abs(measured_slope - profile.derivative(midpoint_x)))
        # The mesh secant approximates the analytic tangent over each interval.
        # This bound is in dimensionless dz/dx, not millimetres.
        self.assertLess(max(slope_errors), 2e-3)


    def test_adaptive_mesh_ring_heights_follow_rocker_and_respect_chord_tolerance(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-100.0, 0.0, 0.0),
            LongitudinalProfilePoint(0.0, 20.0, 0.0),
            LongitudinalProfilePoint(100.0, 0.0, 0.0),
        ))
        stations = (
            BoardStation(-100.0, 0.0, 20.0),
            BoardStation(0.0, 100.0, 20.0),
            BoardStation(100.0, 0.0, 20.0),
        )
        tolerance = 0.1
        definition = BoardDefinition(
            "adaptive-rocker-check", stations, 48, 1,
            rocker_profile=profile, rocker_max_deviation_mm=tolerance,
        )
        mesh = generate_board_mesh(definition)
        ring_count = (len(mesh.vertices) - 2) // definition.perimeter_samples
        ring_x = []
        for ring in range(ring_count):
            x, _, z = mesh.vertices[ring * definition.perimeter_samples]
            ring_x.append(x)
            # At perimeter index zero, the generator's deck centre is
            # bottom_z + thickness + deck crown (3 mm by default).
            self.assertAlmostEqual(z - 23.0, profile.evaluate(x), delta=1e-9)

        self.assertEqual(ring_x, sorted(set(ring_x)))
        self.assertGreater(len(ring_x), len(stations))
        measured_error = 0.0
        for x0, x1 in zip(ring_x, ring_x[1:]):
            z0, z1 = profile.evaluate(x0), profile.evaluate(x1)
            for index in range(1, 200):
                fraction = index / 200.0
                x = x0 + fraction * (x1 - x0)
                chord_z = z0 + fraction * (z1 - z0)
                measured_error = max(
                    measured_error, abs(profile.evaluate(x) - chord_z)
                )
        self.assertLessEqual(measured_error, tolerance + 1e-9)
        self.assertTrue(mesh.is_watertight)
        self.assertGreater(mesh.volume_litres, 0.0)

    def test_mesh_reports_exact_zero_area_triangles(self):
        mesh = BoardMesh(
            vertices=(
                (0.0, 0.0, 0.0),
                (1.0, 0.0, 0.0),
                (2.0, 0.0, 0.0),  # collinear with the first two vertices
                (0.0, 1.0, 0.0),
            ),
            faces=((0, 1, 2), (0, 1, 3), (0, 0, 3)),
        )
        self.assertEqual(mesh.degenerate_face_indices, (0, 2))

    def test_generated_default_mesh_has_no_exact_zero_area_triangles(self):
        mesh = generate_board_mesh(default_board_definition())
        self.assertEqual(mesh.degenerate_face_indices, ())

if __name__ == "__main__":
    unittest.main()
