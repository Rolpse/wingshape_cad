import unittest
from src.cam.estlcam_nc_validator import AxisLimit, EstlcamNCValidator


class NCParserHardeningTests(unittest.TestCase):
    def setUp(self):
        self.validator = EstlcamNCValidator(
            expected_unit="mm",
            axis_limits={"X": AxisLimit(-100, 100), "Y": AxisLimit(-50, 50), "Z": AxisLimit(-20, 20)},
            maximum_feed=1500,
        )

    def test_accepts_safe_explicit_linear_fixture(self):
        program = """(synthetic parser fixture; NOT FOR MACHINE EXECUTION)
N10 G00 X0 Y0 Z10
N20 G01 X10 Y5 Z0 F1200"""
        report = self.validator.validate(program)
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.motion_lines, 2)

    def test_rejects_unicode_digits(self):
        for line in ("G01 X١٢ Y0 Z0 F100", "G01 X12 Y0 Z0 F١٠٠"):
            with self.subTest(line=line):
                self.assertFalse(self.validator.validate(line).ok)

    def test_rejects_signed_or_decimal_line_numbers(self):
        for n in ("+10", "-10", "10.0", "١٠"):
            with self.subTest(n=n):
                self.assertFalse(self.validator.validate(f"N{n} G00 X0").ok)

    def test_rejects_overflow_and_underflow(self):
        for token in ("1" + "0" * 400, "0." + "0" * 400 + "1"):
            with self.subTest(token=token[:20]):
                self.assertFalse(self.validator.validate(f"G01 X{token}").ok)

    def test_rejects_feed_word_on_rapid_move(self):
        report = self.validator.validate("G00 X10 Y0 Z5 F500")
        self.assertFalse(report.ok)
        self.assertTrue(any("not accepted on rapid G00" in e for e in report.errors))

    def test_rejects_feed_above_configured_limit(self):
        report = self.validator.validate("G01 X1 Y1 Z0 F1500.01")
        self.assertFalse(report.ok)
        self.assertTrue(any("exceeds configured maximum" in e for e in report.errors))

    def test_rejects_bad_axis_limit_mapping_and_invalid_feed_limit(self):
        with self.assertRaises(ValueError):
            EstlcamNCValidator(axis_limits={"A": AxisLimit(0, 1)})
        for value in (0, -1, float("inf")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                EstlcamNCValidator(maximum_feed=value)


    def test_lexical_errors_report_line_and_column(self):
        report = self.validator.validate("G01 X1 @Y2")
        self.assertFalse(report.ok)
        self.assertTrue(any("line 1, column 8" in error for error in report.errors), report.errors)

    def test_trailing_syntax_reports_column(self):
        report = self.validator.validate("G01 X1 @")
        self.assertFalse(report.ok)
        self.assertTrue(any("line 1, column 8" in error for error in report.errors), report.errors)

    def test_failed_line_does_not_update_position(self):
        report = self.validator.validate("""G00 X1 Y1 Z1
G01 X200 Y2 Z2 F100""")
        self.assertFalse(report.ok)
        self.assertEqual(report.final_position, {"X": 1.0, "Y": 1.0, "Z": 1.0})


if __name__ == "__main__":
    unittest.main()
