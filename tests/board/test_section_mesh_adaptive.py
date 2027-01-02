import unittest

from src.board.longitudinal import LongitudinalProfile, LongitudinalProfilePoint
from src.board.section_mesh import generate_section_loft_mesh
from src.board.sections import BoardCrossSection, TransverseProfile, interpolate_cross_section


class AdaptiveSectionLoftTests(unittest.TestCase):
    def sections(self):
        return (
            BoardCrossSection("nose", 0.0, 180.0, 70.0),
            BoardCrossSection("tail", 1000.0, 260.0, 70.0),
        )

    def profile(self):
        return LongitudinalProfile((
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(500.0, 35.0, 0.0),
            LongitudinalProfilePoint(1000.0, 0.0, 0.0),
        ))

    def test_adaptive_rocker_samples_drive_all_deck_and_bottom_rings(self):
        sections = self.sections()
        profile = self.profile()
        tolerance = 0.2
        fixed = generate_section_loft_mesh(
            sections, lateral_samples=12, longitudinal_samples_per_interval=1,
            rocker_profile=profile,
        )
        adaptive = generate_section_loft_mesh(
            sections, lateral_samples=12, longitudinal_samples_per_interval=1,
            rocker_profile=profile, rocker_max_deviation_mm=tolerance,
        )
        ring_size = 2 * (12 + 1)
        ring_count = (len(adaptive.vertices) - 2) // ring_size
        self.assertGreater(ring_count, 2)
        self.assertGreater(len(adaptive.vertices), len(fixed.vertices))

        ring_x = []
        for ring in range(ring_count):
            vertices = adaptive.vertices[ring * ring_size:(ring + 1) * ring_size]
            x = vertices[0][0]
            ring_x.append(x)
            expected_offset = profile.evaluate(x)
            # Deck is stored left-to-right, bottom right-to-left.
            for vertex in vertices[:13]:
                self.assertAlmostEqual(vertex[2] - 70.0, expected_offset, delta=1e-10)
            for vertex in vertices[13:]:
                self.assertAlmostEqual(vertex[2], expected_offset, delta=1e-10)

        self.assertEqual(ring_x, sorted(set(ring_x)))
        measured_error = 0.0
        for x0, x1 in zip(ring_x, ring_x[1:]):
            z0, z1 = profile.evaluate(x0), profile.evaluate(x1)
            for index in range(1, 1000):
                t = index / 1000.0
                x = x0 + t * (x1 - x0)
                chord = z0 + t * (z1 - z0)
                measured_error = max(measured_error, abs(profile.evaluate(x) - chord))
        self.assertLessEqual(measured_error, tolerance + 1e-9)
        self.assertTrue(adaptive.is_watertight)
        self.assertGreater(adaptive.signed_volume_mm3(), 0.0)

        # The cap centres receive the endpoint rocker offsets too.
        self.assertAlmostEqual(adaptive.vertices[-2][2] - 35.0, profile.evaluate(0.0))
        self.assertAlmostEqual(adaptive.vertices[-1][2] - 35.0, profile.evaluate(1000.0))

    def test_adaptive_section_sampling_controls_deck_and_bottom_chord_error(self):
        sections = (
            BoardCrossSection(
                "left", 0.0, 300.0, 70.0,
                bottom=TransverseProfile(
                    "single_concave", depth_mm=1.0, half_width_u=0.25
                ),
                deck=__import__("src.board.sections", fromlist=["TransverseProfile"]).TransverseProfile(
                    "dome", depth_mm=1.0
                ),
            ),
            BoardCrossSection(
                "right", 1000.0, 500.0, 70.0,
                bottom=__import__("src.board.sections", fromlist=["TransverseProfile"]).TransverseProfile(
                    "single_concave", depth_mm=12.0, half_width_u=0.9
                ),
                deck=__import__("src.board.sections", fromlist=["TransverseProfile"]).TransverseProfile(
                    "dome", depth_mm=9.0
                ),
            ),
        )
        tolerance = 0.05
        mesh = generate_section_loft_mesh(
            sections, lateral_samples=12, longitudinal_samples_per_interval=1,
            section_max_deviation_mm=tolerance,
        )
        ring_size = 2 * (12 + 1)
        ring_count = (len(mesh.vertices) - 2) // ring_size
        self.assertGreater(ring_count, 2)
        ring_x = [mesh.vertices[i * ring_size][0] for i in range(ring_count)]
        self.assertEqual(ring_x, sorted(set(ring_x)))

        max_measured_error = 0.0
        for ring_index, (x0, x1) in enumerate(zip(ring_x, ring_x[1:])):
            a = mesh.vertices[ring_index * ring_size:(ring_index + 1) * ring_size]
            b = mesh.vertices[(ring_index + 1) * ring_size:(ring_index + 2) * ring_size]
            for step in range(1, 256):
                t = step / 256.0
                x = x0 + (x1 - x0) * t
                exact = interpolate_cross_section(sections[0], sections[1], x)
                for lateral_index, u in enumerate(
                    [-1.0 + 2.0 * j / 12 for j in range(13)]
                ):
                    exact_bottom, exact_deck = exact.evaluate(u)
                    mesh_deck = a[lateral_index][2] + (
                        b[lateral_index][2] - a[lateral_index][2]
                    ) * t
                    bottom_offset = 13 + (12 - lateral_index)
                    mesh_bottom = a[bottom_offset][2] + (
                        b[bottom_offset][2] - a[bottom_offset][2]
                    ) * t
                    max_measured_error = max(
                        max_measured_error, abs(exact_deck - mesh_deck),
                        abs(exact_bottom - mesh_bottom),
                    )
        self.assertLessEqual(max_measured_error, tolerance + 1e-8)
        self.assertTrue(mesh.is_watertight)
        self.assertGreater(mesh.signed_volume_mm3(), 0.0)

    def test_sampling_counts_must_be_integers_not_booleans(self):
        for lateral, longitudinal in (
            (12.5, 1), (True, 1), (12, 1.5), (12, True),
        ):
            with self.subTest(lateral=lateral, longitudinal=longitudinal):
                with self.assertRaisesRegex(ValueError, "integer"):
                    generate_section_loft_mesh(
                        self.sections(), lateral_samples=lateral,
                        longitudinal_samples_per_interval=longitudinal,
                    )

    def test_section_adaptive_tolerance_must_be_finite_and_positive(self):
        for tolerance in (0.0, -0.1, float("nan"), float("inf")):
            with self.subTest(tolerance=tolerance), self.assertRaisesRegex(
                ValueError, "section_max_deviation_mm must be finite and positive"
            ):
                generate_section_loft_mesh(
                    self.sections(), section_max_deviation_mm=tolerance
                )

    def test_adaptive_tolerance_requires_profile_and_valid_positive_value(self):
        with self.assertRaisesRegex(ValueError, "requires a rocker_profile"):
            generate_section_loft_mesh(
                self.sections(), rocker_max_deviation_mm=0.2
            )
        profile = self.profile()
        for tolerance in (0.0, -0.1, float("nan"), float("inf")):
            with self.assertRaisesRegex(ValueError, "finite and positive"):
                generate_section_loft_mesh(
                    self.sections(), rocker_profile=profile,
                    rocker_max_deviation_mm=tolerance,
                )


if __name__ == "__main__":
    unittest.main()
