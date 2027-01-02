import unittest

from src.board.section_mesh import generate_section_loft_mesh
from src.board.sections import BoardCrossSection, TransverseProfile


def section(section_id, x, width, thickness, bottom=None, deck=None):
    return BoardCrossSection(section_id, x, width, thickness,
                             bottom=bottom or TransverseProfile(),
                             deck=deck or TransverseProfile())


class SectionLoftMeshTests(unittest.TestCase):
    def test_two_sections_make_closed_positive_volume_mesh(self):
        mesh = generate_section_loft_mesh([
            section("nose", 0, 180, 70), section("tail", 1000, 260, 80)
        ], lateral_samples=24)
        self.assertTrue(mesh.is_watertight)
        self.assertGreater(mesh.volume_litres, 0)
        self.assertGreater(mesh.signed_volume_mm3(), 0)
        self.assertGreater(mesh.signed_volume_mm3(), 0)

    def test_independent_asymmetric_profiles_are_lofted(self):
        profile = TransverseProfile("v", left_depth_mm=2, right_depth_mm=5)
        mesh = generate_section_loft_mesh([
            BoardCrossSection("a", 0, 300, 80, symmetry="asymmetric", bottom=profile),
            BoardCrossSection("b", 500, 420, 90, symmetry="asymmetric", bottom=profile,
                              deck=TransverseProfile("dome", depth_mm=2)),
        ])
        self.assertTrue(mesh.is_watertight)
        self.assertGreater(mesh.volume_litres, 0)

    def test_rocker_offsets_every_section_mesh_vertex_and_caps(self):
        from src.board.longitudinal import LongitudinalProfile, LongitudinalProfilePoint

        sections = [
            section("nose", 0, 180, 70),
            section("mid", 500, 260, 80),
            section("tail", 1000, 220, 75),
        ]
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(0, 2, 0.01),
            LongitudinalProfilePoint(500, 12, 0.0),
            LongitudinalProfilePoint(1000, 4, -0.01),
        ))
        baseline = generate_section_loft_mesh(sections, lateral_samples=12,
                                               longitudinal_samples_per_interval=3)
        raised = generate_section_loft_mesh(sections, lateral_samples=12,
                                             longitudinal_samples_per_interval=3,
                                             rocker_profile=profile)

        self.assertEqual(len(baseline.vertices), len(raised.vertices))
        max_error = 0.0
        for base_vertex, raised_vertex in zip(baseline.vertices, raised.vertices):
            self.assertAlmostEqual(base_vertex[0], raised_vertex[0], places=12)
            self.assertAlmostEqual(base_vertex[1], raised_vertex[1], places=12)
            expected = profile.evaluate(base_vertex[0])
            max_error = max(max_error, abs((raised_vertex[2] - base_vertex[2]) - expected))
        self.assertLessEqual(max_error, 1e-10)
        self.assertTrue(raised.is_watertight)
        self.assertAlmostEqual(raised.volume_litres, baseline.volume_litres, places=9)

    def test_rocker_profile_must_cover_all_section_positions(self):
        from src.board.longitudinal import LongitudinalProfile, LongitudinalProfilePoint

        profile = LongitudinalProfile((
            LongitudinalProfilePoint(100, 0, 0),
            LongitudinalProfilePoint(900, 0, 0),
        ))
        with self.assertRaisesRegex(ValueError, "cover"):
            generate_section_loft_mesh(
                [section("nose", 0, 180, 70), section("tail", 1000, 220, 75)],
                rocker_profile=profile,
            )

    def test_sections_must_be_ordered(self):
        with self.assertRaisesRegex(ValueError, "increasing"):
            generate_section_loft_mesh([section("b", 10, 200, 80), section("a", 0, 200, 80)])

    def test_lateral_sample_count_must_be_even(self):
        with self.assertRaisesRegex(ValueError, "even"):
            generate_section_loft_mesh([section("a", 0, 200, 80), section("b", 100, 200, 80)],
                                       lateral_samples=9)


if __name__ == "__main__":
    unittest.main()
