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

    def test_rejects_x_intervals_that_overflow_or_underflow_derivative_arithmetic(self):
        for points in (
            (
                LongitudinalProfilePoint(-1.0e308, 0.0, 0.0),
                LongitudinalProfilePoint(1.0e308, 0.0, 0.0),
            ),
            (
                LongitudinalProfilePoint(0.0, 0.0, 0.0),
                LongitudinalProfilePoint(1.0e-200, 0.0, 0.0),
            ),
        ):
            with self.subTest(points=points), self.assertRaisesRegex(ValueError, "interval"):
                LongitudinalProfile(points)

    def test_accepts_large_but_numerically_representable_x_interval(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-1.0e150, 0.0, 0.0),
            LongitudinalProfilePoint(1.0e150, 0.0, 0.0),
        ))
        self.assertEqual(profile.evaluate(0.0), 0.0)
        self.assertEqual(profile.derivative(0.0), 0.0)
        self.assertTrue(math.isfinite(profile.second_derivative(0.0)))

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

    def test_second_derivative_and_curvature_match_known_parabola(self):
        # z=x² over a symmetric interval is represented exactly by Hermite
        # data when endpoint slopes are supplied as dz/dx=2x.
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-10.0, 100.0, -20.0),
            LongitudinalProfilePoint(10.0, 100.0, 20.0),
        ))
        self.assertAlmostEqual(profile.second_derivative(0.0), 2.0, places=12)
        self.assertAlmostEqual(profile.curvature(0.0), 2.0, places=12)
        self.assertAlmostEqual(profile.second_derivative(5.0), 2.0, places=12)

    def test_c2_interpolation_preserves_knots_and_endpoint_tangents(self):
        source = LongitudinalProfile((
            LongitudinalProfilePoint(-900.0, 4.0, -0.015),
            LongitudinalProfilePoint(-500.0, 18.0, 0.0),
            LongitudinalProfilePoint(120.0, 7.0, 0.0),
            LongitudinalProfilePoint(900.0, 11.0, 0.012),
        ))
        smoothed = source.with_c2_continuity()

        self.assertEqual(
            tuple((p.x_mm, p.z_mm) for p in smoothed.points),
            tuple((p.x_mm, p.z_mm) for p in source.points),
        )
        self.assertEqual(smoothed.points[0].dz_dx, source.points[0].dz_dx)
        self.assertEqual(smoothed.points[-1].dz_dx, source.points[-1].dz_dx)
        for x_mm, left, right, jump in smoothed.second_derivative_jumps():
            with self.subTest(x_mm=x_mm):
                self.assertAlmostEqual(left, right, delta=1e-12)
                self.assertAlmostEqual(jump, 0.0, delta=1e-12)
        self.assertTrue(all(math.isfinite(p.dz_dx) for p in smoothed.points))

    def test_c2_interpolation_reproduces_nonuniform_quadratic_exactly(self):
        source = LongitudinalProfile((
            LongitudinalProfilePoint(-30.0, 900.0, -60.0),
            LongitudinalProfilePoint(-7.0, 49.0, 0.0),
            LongitudinalProfilePoint(11.0, 121.0, 0.0),
            LongitudinalProfilePoint(40.0, 1600.0, 80.0),
        ))
        smoothed = source.with_c2_continuity()
        for point in smoothed.points:
            self.assertAlmostEqual(point.dz_dx, 2.0 * point.x_mm, places=10)
        for x_mm, left, right, jump in smoothed.second_derivative_jumps():
            self.assertAlmostEqual(left, 2.0, places=10)
            self.assertAlmostEqual(right, 2.0, places=10)
            self.assertAlmostEqual(jump, 0.0, places=10)

    def test_c2_interpolation_leaves_two_point_profile_unchanged(self):
        source = LongitudinalProfile((
            LongitudinalProfilePoint(-100.0, 5.0, -0.03),
            LongitudinalProfilePoint(250.0, 12.0, 0.04),
        ))
        self.assertIs(source.with_c2_continuity(), source)

    def test_second_derivative_sides_reports_g2_jump_at_internal_knot(self):
        profile = self.profile()
        left, right = profile.second_derivative_sides(0.0)
        self.assertTrue(math.isfinite(left))
        self.assertTrue(math.isfinite(right))
        self.assertGreater(abs(left - right), 1e-8)

    def test_second_derivative_sides_is_continuous_for_matching_quadratic_segments(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-10.0, 100.0, -20.0),
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(10.0, 100.0, 20.0),
        ))
        left, right = profile.second_derivative_sides(0.0)
        self.assertAlmostEqual(left, 2.0, places=12)
        self.assertAlmostEqual(right, 2.0, places=12)

    def test_second_derivative_jumps_reports_all_internal_knots_in_order(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-900.0, 0.0, 0.0),
            LongitudinalProfilePoint(-200.0, 20.0, 0.01),
            LongitudinalProfilePoint(300.0, 10.0, -0.02),
            LongitudinalProfilePoint(900.0, 0.0, 0.0),
        ))
        reports = profile.second_derivative_jumps()
        self.assertEqual(tuple(report[0] for report in reports), (-200.0, 300.0))
        for x_mm, left, right, jump in reports:
            self.assertTrue(math.isfinite(left))
            self.assertTrue(math.isfinite(right))
            self.assertAlmostEqual(jump, abs(left - right), places=14)
            self.assertGreaterEqual(jump, 0.0)

    def test_second_derivative_jumps_are_zero_for_matching_quadratic_segments(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-10.0, 100.0, -20.0),
            LongitudinalProfilePoint(0.0, 0.0, 0.0),
            LongitudinalProfilePoint(10.0, 100.0, 20.0),
        ))
        reports = profile.second_derivative_jumps()
        self.assertEqual(len(reports), 1)
        self.assertAlmostEqual(reports[0][3], 0.0, places=12)

    def test_second_derivative_jumps_is_empty_without_internal_knots(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-10.0, 0.0, 0.0),
            LongitudinalProfilePoint(10.0, 0.0, 0.0),
        ))
        self.assertEqual(profile.second_derivative_jumps(), ())

    def test_second_derivative_sides_rejects_non_knot_and_endpoints(self):
        profile = self.profile()
        for x in (-800.0, -1.0, 800.0, float("nan"), float("inf")):
            with self.subTest(x=x), self.assertRaises(ValueError):
                profile.second_derivative_sides(x)

    def test_adaptive_sampling_refines_curved_regions_and_keeps_knots(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(-800.0, 0.0, 0.0),
            LongitudinalProfilePoint(0.0, 80.0, 0.0),
            LongitudinalProfilePoint(800.0, 0.0, 0.0),
        ))
        samples = profile.adaptive_sample(0.25)
        self.assertEqual(samples[0], (-800.0, 0.0))
        self.assertEqual(samples[-1], (800.0, 0.0))
        self.assertIn((0.0, 80.0), samples)
        self.assertGreater(len(samples), 3)
        for left, right in zip(profile.points, profile.points[1:]):
            self.assertIn((left.x_mm, left.z_mm), samples)
            self.assertIn((right.x_mm, right.z_mm), samples)

    def test_adaptive_sampling_bounds_actual_cubic_chord_deviation(self):
        profile = LongitudinalProfile((
            LongitudinalProfilePoint(0.0, 0.0, 0.08),
            LongitudinalProfilePoint(100.0, 5.0, -0.03),
        ))
        tolerance = 0.05
        samples = profile.adaptive_sample(tolerance)
        self.assertGreater(len(samples), 2)

        # Dense independent verification of every emitted chord. This is a
        # regression check; the implementation itself checks analytic extrema.
        observed_max = 0.0
        for (x0, z0), (x1, z1) in zip(samples, samples[1:]):
            for index in range(1, 1000):
                t = index / 1000.0
                x = x0 + t * (x1 - x0)
                chord_z = z0 + t * (z1 - z0)
                observed_max = max(observed_max, abs(profile.evaluate(x) - chord_z))
        self.assertLessEqual(observed_max, tolerance + 1e-10)

    def test_adaptive_sampling_is_scale_invariant_for_tiny_profiles(self):
        points = (
            LongitudinalProfilePoint(0.0, 0.0, 0.08),
            LongitudinalProfilePoint(100.0, 5.0, -0.03),
        )
        unit_profile = LongitudinalProfile(points)
        scale = 1e-16
        tiny_profile = LongitudinalProfile(tuple(
            LongitudinalProfilePoint(p.x_mm, p.z_mm * scale, p.dz_dx * scale)
            for p in points
        ))
        unit_samples = unit_profile.adaptive_sample(0.05)
        tiny_samples = tiny_profile.adaptive_sample(0.05 * scale)
        self.assertEqual(
            tuple(x for x, _ in unit_samples),
            tuple(x for x, _ in tiny_samples),
        )
        for (_, unit_z), (_, tiny_z) in zip(unit_samples, tiny_samples):
            self.assertAlmostEqual(tiny_z / scale, unit_z, places=12)

    def test_adaptive_sampling_rejects_invalid_tolerance_and_depth(self):
        profile = self.profile()
        for tolerance in (0.0, -1.0, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                profile.adaptive_sample(tolerance)
        with self.assertRaisesRegex(ValueError, "max_depth"):
            profile.adaptive_sample(0.001, max_depth=0)

    def test_rejects_invalid_sample_count(self):
        profile = self.profile()
        for count in (1, 0, -3):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "At least two"):
                profile.sample(count)

    def test_sample_count_must_be_integer_not_boolean(self):
        profile = self.profile()
        for count in (2.5, 2.0, True, False, "10"):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "count must be an integer"):
                profile.sample(count)

    def test_sample_accepts_integer_count_and_preserves_endpoints(self):
        samples = self.profile().sample(7)
        self.assertEqual(len(samples), 7)
        self.assertEqual(samples[0][0], -800.0)
        self.assertEqual(samples[-1][0], 800.0)


if __name__ == "__main__":
    unittest.main()
