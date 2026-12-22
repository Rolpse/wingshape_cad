import unittest

from src.board.sections import BoardCrossSection, TransverseProfile


class TransverseProfileTests(unittest.TestCase):
    def test_flat_is_constant(self):
        p = TransverseProfile("flat")
        self.assertEqual([p.evaluate(u) for u in (-1, -0.5, 0, 0.5, 1)], [0] * 5)

    def test_v_rises_from_keel_to_rails(self):
        p = TransverseProfile("v", depth_mm=4)
        self.assertEqual(p.evaluate(0), 0)
        self.assertAlmostEqual(p.evaluate(1), 4)
        self.assertAlmostEqual(p.evaluate(-1), 4)

    def test_single_concave_has_center_depression(self):
        p = TransverseProfile("single_concave", depth_mm=3, half_width_u=0.6)
        self.assertAlmostEqual(p.evaluate(0), -3)
        self.assertAlmostEqual(p.evaluate(0.6), 0)
        self.assertAlmostEqual(p.evaluate(1), 0)

    def test_double_concave_has_two_depressions(self):
        p = TransverseProfile("double_concave", depth_mm=2,
                              center_u=0.4, half_width_u=0.2)
        self.assertAlmostEqual(p.evaluate(-0.4), -2)
        self.assertAlmostEqual(p.evaluate(0.4), -2)
        self.assertGreater(p.evaluate(0), p.evaluate(0.4))

    def test_dome_is_highest_at_center(self):
        p = TransverseProfile("dome", depth_mm=5)
        self.assertAlmostEqual(p.evaluate(0), 5)
        self.assertAlmostEqual(p.evaluate(1), 0)

    def test_asymmetric_v_allowed_only_when_declared_asymmetric(self):
        profile = TransverseProfile("v", depth_mm=0, left_depth_mm=2, right_depth_mm=5)
        BoardCrossSection("asym", 0, 500, 80, symmetry="asymmetric", bottom=profile)
        with self.assertRaisesRegex(ValueError, "asymmetric profile"):
            BoardCrossSection("wrong-mode", 0, 500, 80, symmetry="symmetric", bottom=profile)

    def test_deck_bottom_crossing_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "thickness"):
            BoardCrossSection(
                "crossing", 0, 500, 2,
                bottom=TransverseProfile("flat"),
                deck=TransverseProfile("single_concave", depth_mm=3),
            )

    def test_analytic_derivatives_match_finite_differences_away_from_knots(self):
        profiles = (
            (TransverseProfile("flat"), 0.31),
            (TransverseProfile("v", depth_mm=4.0), 0.31),
            (TransverseProfile("single_concave", depth_mm=3.0, half_width_u=0.8), 0.31),
            (TransverseProfile("double_concave", depth_mm=2.0, center_u=0.4,
                               half_width_u=0.3), 0.62),
            (TransverseProfile("dome", depth_mm=5.0), 0.31),
            (TransverseProfile("standing_area", depth_mm=4.0,
                               standing_half_width_u=0.3, blend_width_u=0.4), 0.51),
        )
        step = 1e-6
        for profile, u in profiles:
            with self.subTest(kind=profile.kind):
                numerical = (profile.evaluate(u + step) - profile.evaluate(u - step)) / (2 * step)
                self.assertAlmostEqual(profile.derivative(u), numerical, delta=2e-6)

    def test_symmetric_profile_derivative_has_odd_parity(self):
        profiles = (
            TransverseProfile("single_concave", depth_mm=3.0),
            TransverseProfile("dome", depth_mm=5.0),
            TransverseProfile("standing_area", depth_mm=2.0),
        )
        for profile in profiles:
            with self.subTest(kind=profile.kind):
                for u in (0.17, 0.42, 0.83):
                    self.assertAlmostEqual(profile.derivative(-u), -profile.derivative(u), delta=1e-12)

    def test_derivative_rejects_nonfinite_and_out_of_domain_coordinates(self):
        profile = TransverseProfile("dome", depth_mm=2.0)
        for u in (float("nan"), float("inf"), -1.01, 1.01):
            with self.subTest(u=u), self.assertRaises(ValueError):
                profile.derivative(u)

    def test_u_outside_domain_rejected(self):
        with self.assertRaises(ValueError):
            TransverseProfile().evaluate(1.01)

    def test_section_evaluates_independent_surfaces(self):
        section = BoardCrossSection(
            "mid", 0, 520, 90, bottom_z_mm=8,
            bottom=TransverseProfile("single_concave", depth_mm=2),
            deck=TransverseProfile("dome", depth_mm=4),
        )
        b, d = section.evaluate(0)
        self.assertAlmostEqual(b, 6)
        self.assertAlmostEqual(d, 102)


class CrossSectionInterpolationTests(unittest.TestCase):
    def sections(self):
        left = BoardCrossSection(
            "left", -400.0, 300.0, 45.0, bottom_z_mm=2.0,
            bottom=TransverseProfile("single_concave", depth_mm=2.0, half_width_u=0.5),
            deck=TransverseProfile("dome", depth_mm=1.0),
        )
        right = BoardCrossSection(
            "right", 400.0, 500.0, 55.0, bottom_z_mm=6.0,
            bottom=TransverseProfile("single_concave", depth_mm=4.0, half_width_u=0.8),
            deck=TransverseProfile("dome", depth_mm=3.0),
        )
        return left, right

    def test_midpoint_interpolates_station_and_profile_parameters(self):
        from src.board.sections import interpolate_cross_section
        left, right = self.sections()
        section = interpolate_cross_section(left, right, 0.0)
        self.assertAlmostEqual(section.width_mm, 400.0)
        self.assertAlmostEqual(section.thickness_mm, 50.0)
        self.assertAlmostEqual(section.bottom_z_mm, 4.0)
        self.assertAlmostEqual(section.bottom.depth_mm, 3.0)
        self.assertAlmostEqual(section.bottom.half_width_u, 0.65)
        self.assertAlmostEqual(section.deck.depth_mm, 2.0)
        self.assertGreater(section.evaluate(0.0)[1], section.evaluate(0.0)[0])

    def test_endpoints_reproduce_endpoint_geometry(self):
        from src.board.sections import interpolate_cross_section
        left, right = self.sections()
        for x, expected in ((left.x_mm, left), (right.x_mm, right)):
            actual = interpolate_cross_section(left, right, x)
            for u in (-1.0, -0.5, 0.0, 0.5, 1.0):
                for actual_z, expected_z in zip(actual.evaluate(u), expected.evaluate(u)):
                    self.assertAlmostEqual(actual_z, expected_z)

    def test_rejects_extrapolation_and_nonfinite_x(self):
        from src.board.sections import interpolate_cross_section
        left, right = self.sections()
        for x in (-401.0, 401.0, float("nan"), float("inf")):
            with self.subTest(x=x), self.assertRaises(ValueError):
                interpolate_cross_section(left, right, x)

    def test_rejects_incompatible_profile_topology_and_symmetry(self):
        from src.board.sections import interpolate_cross_section
        left, right = self.sections()
        different_kind = BoardCrossSection("other", 400.0, 500.0, 55.0, bottom=TransverseProfile("v"))
        with self.assertRaisesRegex(ValueError, "profile kinds"):
            interpolate_cross_section(left, different_kind, 0.0)
        asymmetric = BoardCrossSection("asym", 400.0, 500.0, 55.0, symmetry="asymmetric",
                                       bottom=right.bottom, deck=right.deck)
        with self.assertRaisesRegex(ValueError, "symmetry modes"):
            interpolate_cross_section(left, asymmetric, 0.0)

    def test_rejects_mismatched_optional_parameterization(self):
        from src.board.sections import interpolate_cross_section
        left, right = self.sections()
        side_depths = BoardCrossSection(
            "right", 400.0, 500.0, 55.0,
            bottom=TransverseProfile("single_concave", depth_mm=4.0, half_width_u=0.8,
                                     left_depth_mm=3.0, right_depth_mm=4.0),
            deck=right.deck,
        )
        with self.assertRaisesRegex(ValueError, "parameterization"):
            interpolate_cross_section(left, side_depths, 0.0)


class CrossSectionValidationArgumentTests(unittest.TestCase):
    def setUp(self):
        self.section = BoardCrossSection("validation", 0.0, 420.0, 12.0)

    def test_validate_rejects_non_integer_or_too_small_sample_counts(self):
        for samples in (True, 2, 2.5, 0, -1):
            with self.subTest(samples=samples), self.assertRaisesRegex(ValueError, "samples must be an integer"):
                self.section.validate(samples=samples)

    def test_validate_rejects_nonfinite_or_nonpositive_minimum_thickness(self):
        for minimum in (0.0, -0.1, float("nan"), float("inf"), -float("inf")):
            with self.subTest(minimum=minimum), self.assertRaisesRegex(ValueError, "min_thickness_mm must be finite and positive"):
                self.section.validate(min_thickness_mm=minimum)

    def test_validate_accepts_extreme_valid_sampling_and_thickness_limits(self):
        thin = BoardCrossSection("thin-valid", 0.0, 420.0, 0.100001)
        thin.validate(samples=10001, min_thickness_mm=0.1)
        self.section.validate(samples=3, min_thickness_mm=0.001)

    def test_rail_slopes_are_converted_from_normalized_u_to_physical_y(self):
        section = BoardCrossSection(
            "rail-slopes", 0.0, 400.0, 80.0,
            bottom=TransverseProfile("v", depth_mm=4.0),
            deck=TransverseProfile("dome", depth_mm=5.0),
        )
        left_bottom, left_deck, right_bottom, right_deck = section.rail_slopes_mm_per_mm()
        self.assertAlmostEqual(left_bottom, -0.02)
        self.assertAlmostEqual(left_deck, 0.05)
        self.assertAlmostEqual(right_bottom, 0.02)
        self.assertAlmostEqual(right_deck, -0.05)

    def test_rail_slopes_scale_with_inverse_board_width(self):
        narrow = BoardCrossSection("narrow", 0.0, 200.0, 80.0,
                                   deck=TransverseProfile("dome", depth_mm=5.0))
        wide = BoardCrossSection("wide", 0.0, 400.0, 80.0,
                                 deck=TransverseProfile("dome", depth_mm=5.0))
        narrow_slope = narrow.rail_slopes_mm_per_mm()[1]
        wide_slope = wide.rail_slopes_mm_per_mm()[1]
        self.assertAlmostEqual(narrow_slope, 2.0 * wide_slope)
