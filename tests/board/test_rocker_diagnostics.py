import math
import unittest

from src.board.longitudinal import LongitudinalProfile, LongitudinalProfilePoint
from src.board.rocker_diagnostics import rocker_chord_deviation_mm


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


if __name__ == "__main__":
    unittest.main()
