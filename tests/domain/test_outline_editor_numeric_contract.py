"""Regression coverage for the outline adapter's numeric input boundary.

JSON booleans are Python integers, and arbitrary-size Python integers may
overflow when converted to IEEE-754 floats. Neither may enter CAD geometry.
"""
import math
import unittest

from src.domain.outline_editor_adapter import _finite_number, _finite_pair


class OutlineEditorNumericContractTests(unittest.TestCase):
    def test_finite_number_rejects_boolean_even_though_bool_subclasses_int(self):
        for value in (True, False):
            with self.subTest(value=value):
                with self.assertRaisesRegex(ValueError, "JSON number"):
                    _finite_number(value, "coordinate")

    def test_finite_number_rejects_non_finite_and_float_overflow(self):
        for value in (math.nan, math.inf, -math.inf, 10**10000):
            with self.subTest(value_type=type(value).__name__):
                with self.assertRaises(ValueError):
                    _finite_number(value, "coordinate")

    def test_finite_number_accepts_finite_integer_and_float_values(self):
        self.assertEqual(_finite_number(0, "coordinate"), 0.0)
        self.assertEqual(_finite_number(-125, "coordinate"), -125.0)
        self.assertEqual(_finite_number(12.5, "coordinate"), 12.5)

    def test_finite_pair_rejects_boolean_components_and_wrong_shapes(self):
        for value in ([True, 1], [1, False], [1], [1, 2, 3], "1,2", None):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    _finite_pair(value, "anchor position")

    def test_finite_pair_returns_only_finite_float_coordinates(self):
        self.assertEqual(_finite_pair([12, -34.5], "anchor position"), (12.0, -34.5))


if __name__ == "__main__":
    unittest.main()
