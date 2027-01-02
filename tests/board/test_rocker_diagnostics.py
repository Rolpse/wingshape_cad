import math
import unittest

from src.board.geometry import (
    BoardDefinition, BoardMesh, default_board_definition, generate_board_mesh,
)
from src.board.longitudinal import LongitudinalProfile, LongitudinalProfilePoint
from src.board.rocker_diagnostics import (
    mesh_rocker_chord_deviation_mm,
    rocker_chord_deviation_mm,
)


class RockerChordDeviationTests(unittest.TestCase):
    def test_linear_profile_has_zero_chord_deviation(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-100.0, 2.0, 0.03),
            LongitudinalProfilePoint(100.0, 8.0, 0.03),
        ))
        self.assertAlmostEqual(
            rocker_chord_deviation_mm(profile, -100.0, 100.0), 0.0, places=12
        )

    def test_cubic_profile_uses_interior_extremum_not_fixed_probes(self):
        # z(x)=x^3 on [0,1], whose maximum distance from its endpoint
        # chord z=x occurs at x=1/sqrt(3).
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(1.0, 1.0, 3.0),
        ))
        expected = 2.0 / (3.0 * math.sqrt(3.0))
        self.assertAlmostEqual(
            rocker_chord_deviation_mm(profile, 0.0, 1.0), expected, places=12
        )

    def test_subinterval_is_measured_in_its_own_endpoint_chord(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(1.0, 1.0, 3.0),
        ))
        result = rocker_chord_deviation_mm(profile, 0.2, 0.8)
        self.assertGreater(result, 0.0)
        self.assertLess(result, 2.0 / (3.0 * math.sqrt(3.0)))

    def test_interval_may_end_at_but_may_not_cross_internal_knot(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(1.0, 1.0, 0.0),
            LongitudinalProfilePoint(2.0, 0.0, 0.0),
        ))
        self.assertGreater(rocker_chord_deviation_mm(profile, 0.0, 1.0), 0.0)
        with self.assertRaisesRegex(ValueError, "must not cross"):
            rocker_chord_deviation_mm(profile, 0.5, 1.5)

    def test_rejects_invalid_interval_and_nonfinite_coordinates(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(1.0, 0.0, 0.0),
        ))
        for x0, x1 in ((0.5, 0.5), (1.0, 0.0), (-1.0, 0.5), (0.5, 2.0),
                       (float("nan"), 1.0), (0.0, float("inf"))):
            with self.subTest(x0=x0, x1=x1), self.assertRaises(ValueError):
                rocker_chord_deviation_mm(profile, x0, x1)

    def test_adaptive_mesh_ring_intervals_meet_exact_rocker_tolerance(self):
        base = default_board_definition()
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 3.0, 0.0),
            LongitudinalProfilePoint(-250.0, 24.0, 0.025),
            LongitudinalProfilePoint(310.0, 5.0, -0.018),
            LongitudinalProfilePoint(800.0, 12.0, 0.0),
        ))
        tolerance_mm = 0.12
        definition = BoardDefinition(
            base.name,
            base.stations,
            perimeter_samples=48,
            longitudinal_samples_per_interval=3,
            rocker_profile=profile,
            rocker_max_deviation_mm=tolerance_mm,
        )
        mesh = generate_board_mesh(definition)

        measured_mm = mesh_rocker_chord_deviation_mm(
            profile, mesh, definition.perimeter_samples
        )
        self.assertLessEqual(measured_mm, tolerance_mm + 1e-10)
        self.assertTrue(mesh.is_watertight)
        self.assertGreater(mesh.volume_litres, 0.0)

    def test_mesh_diagnostic_includes_both_tip_cap_intervals(self):
        base = default_board_definition()
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 0.0, 0.30),
            LongitudinalProfilePoint(-650.0, 18.0, 0.0),
            LongitudinalProfilePoint(650.0, 12.0, 0.0),
            LongitudinalProfilePoint(800.0, 0.0, -0.30),
        ))
        definition = BoardDefinition(
            base.name, base.stations, perimeter_samples=48,
            longitudinal_samples_per_interval=2, rocker_profile=profile,
        )
        mesh = generate_board_mesh(definition)
        ring_count = (len(mesh.vertices) - 2) // definition.perimeter_samples
        ring_x = [
            mesh.vertices[index * definition.perimeter_samples][0]
            for index in range(ring_count)
        ]
        cap_x = (mesh.vertices[-2][0], mesh.vertices[-1][0])
        interval_x = sorted({
            cap_x[0], *ring_x, cap_x[1],
            *(point.x_mm for point in profile.points),
        })
        expected = max(
            rocker_chord_deviation_mm(profile, x0, x1)
            for x0, x1 in zip(interval_x, interval_x[1:])
        )
        cap_expected = max(
            rocker_chord_deviation_mm(profile, cap_x[0], ring_x[0]),
            rocker_chord_deviation_mm(profile, ring_x[-1], cap_x[1]),
        )
        ring_only_x = sorted({
            *ring_x, *(point.x_mm for point in profile.points
                       if ring_x[0] <= point.x_mm <= ring_x[-1]),
        })
        ring_only = max(
            rocker_chord_deviation_mm(profile, x0, x1)
            for x0, x1 in zip(ring_only_x, ring_only_x[1:])
        )
        measured = mesh_rocker_chord_deviation_mm(
            profile, mesh, definition.perimeter_samples
        )
        self.assertGreater(cap_expected, ring_only)
        self.assertAlmostEqual(measured, expected, places=12)

    def test_mesh_diagnostic_rejects_invalid_ring_layout_and_sampling(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(10.0, 1.0, 0.0),
        ))
        invalid_mesh = BoardMesh(
            vertices=((0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)),
            faces=(),
        )
        for perimeter_samples in (True, 2, 3.5, 3):
            with self.subTest(perimeter_samples=perimeter_samples):
                with self.assertRaises(ValueError):
                    mesh_rocker_chord_deviation_mm(
                        profile, invalid_mesh, perimeter_samples
                    )


if __name__ == "__main__":
    unittest.main()
