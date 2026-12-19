import math
import unittest

from src.cam.units import UnitConversionError, convert_length


class LengthUnitConversionTests(unittest.TestCase):
    def test_mm_to_inch_and_back(self):
        self.assertAlmostEqual(convert_length(25.4, source_unit="mm", target_unit="inch"), 1.0)
        self.assertAlmostEqual(convert_length(1, source_unit="inch", target_unit="mm"), 25.4)

    def test_same_unit_is_identity(self):
        self.assertEqual(convert_length(-12.5, source_unit="mm", target_unit="mm"), -12.5)

    def test_unknown_or_missing_unit_is_rejected(self):
        for source, target in ((None, "mm"), ("mm", None), ("cm", "mm"), ("mm", "in")):
            with self.subTest(source=source, target=target), self.assertRaises(UnitConversionError):
                convert_length(1, source_unit=source, target_unit=target)

    def test_non_string_units_are_rejected_with_domain_error(self):
        for source, target in (([], "mm"), ("mm", []), (None, "mm"), ("mm", None)):
            with self.subTest(source=source, target=target), self.assertRaises(UnitConversionError):
                convert_length(1, source_unit=source, target_unit=target)

    def test_non_numeric_boolean_and_non_finite_values_are_rejected(self):
        for value in (True, False, "25.4", math.inf, -math.inf, math.nan):
            with self.subTest(value=value), self.assertRaises(UnitConversionError):
                convert_length(value, source_unit="mm", target_unit="inch")

    def test_overflow_is_rejected(self):
        with self.assertRaises(UnitConversionError):
            convert_length(1e308, source_unit="inch", target_unit="mm")

    def test_underflow_is_not_silently_accepted(self):
        with self.assertRaises(UnitConversionError):
            convert_length(5e-324, source_unit="mm", target_unit="inch")


if __name__ == "__main__":
    unittest.main()
