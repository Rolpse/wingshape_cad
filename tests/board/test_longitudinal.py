import math
import unittest

from src.board.longitudinal import LongitudinalProfile, LongitudinalProfilePoint


class LongitudinalProfileTests(unittest.TestCase):
    def profile(self):
        return LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 18.0, -0.02),
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(800.0, 12.0, 0.015),
        ))

    def test_interpolates_exact_knot_values_and_tangents(self):
        profile = self.profile()
        for point in profile.points:
            self.assertAlmostEqual(profile.evaluate(point.x_mm), point.z_mm, places=10)
            self.assertAlmostEqual(profile.derivative(point.x_mm), point.dz_dx, places=10)

    def test_profile_is_c1_at_internal_knot(self):
        profile = self.profile()
        x = 0.0
        epsilon = 1e-4
        left_slope = (profile.evaluate(x) - profile.evaluate(x - epsilon)) / epsilon
        right_slope = (profile.evaluate(x + epsilon) - profile.evaluate(x)) / epsilon
        self.assertAlmostEqual(left_slope, right_slope, delta=1e-5)

    def test_samples_include_endpoints_and_are_finite(self):
        samples = self.profile().sample(101)
        self.assertEqual(samples[0][0], -800.0)
        self.assertEqual(samples[-1][0], 800.0)
        self.assertTrue(all(math.isfinite(x) and math.isfinite(z) for x, z in samples))

    def test_nonuniform_segments_preserve_knot_data(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-700.0, 10.0, 0.0),
            LongitudinalProfilePoint(-100.0, 4.0, 0.01),
            LongitudinalProfilePoint(800.0, 20.0, 0.0),
        ))
        self.assertAlmostEqual(profile.evaluate(-100.0), 4.0)
        self.assertAlmostEqual(profile.derivative(-100.0), 0.01)

    def test_rejects_duplicate_or_reversed_x(self):
        with self.assertRaisesRegex(ValueError, "strictly increasing"):
            LongitudinalProfile((
                LongitudinalProfilePoint(0, 0, 0),
                LongitudinalProfilePoint(0, 1, 0),
            ))

    def test_rejects_nonfinite_values_and_out_of_domain_queries(self):
        with self.assertRaises(ValueError):
            LongitudinalProfilePoint(0, float("nan"), 0)
        profile = self.profile()
        with self.assertRaisesRegex(ValueError, "outside"):
            profile.evaluate(801)
        with self.assertRaises(ValueError):
            profile.derivative(float("inf"))

    def test_rejects_invalid_sample_count(self):
        with self.assertRaisesRegex(ValueError, "At least two"):
            self.profile().sample(1)


if __name__ == "__main__":
    unittest.main()
