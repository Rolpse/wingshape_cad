import unittest
from pathlib import Path
from src.cam.estlcam_nc_validator import AxisLimit, EstlcamNCValidator

class EstlcamNCValidatorTests(unittest.TestCase):
    def setUp(self):
        self.validator = EstlcamNCValidator(expected_unit="mm", axis_limits={
            "X": AxisLimit(0, 1000), "Y": AxisLimit(0, 500), "Z": AxisLimit(-100, 100)})

    def test_accepts_explicit_linear_xyz_moves(self):
        report = self.validator.validate("G00 X0 Y0 Z10\nG01 X250 Y30 Z-2 F1200")
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.motion_lines, 2)
        self.assertEqual(report.final_position, {"X": 250.0, "Y": 30.0, "Z": -2.0})

    def test_accepts_parenthesized_comment_and_line_number(self):
        report = self.validator.validate("(safe start)\nN10 G00 X0 Y0 Z5")
        self.assertTrue(report.ok, report.errors)

    def test_accepts_semicolon_line_comments(self):
        report = self.validator.validate(
            "G00 X0 Y0 Z5 ; rapid positioning\n"
            "G01 X10 Y10 Z0 F250 ; linear move"
        )
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.motion_lines, 2)
        self.assertEqual(report.final_position, {"X": 10.0, "Y": 10.0, "Z": 0.0})

    def test_semicolon_inside_parenthesized_comment_is_not_a_line_comment(self):
        report = self.validator.validate("G00 X0 Y0 Z5 (setup; safe start)\nG01 X10 Y10 Z0 F250")
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.motion_lines, 2)

    def test_rejects_unmatched_parenthesis_before_semicolon(self):
        report = self.validator.validate("G00 X0 Y0 Z5 (unfinished ; comment")
        self.assertFalse(report.ok)
        self.assertTrue(any("parenthesized comment" in error for error in report.errors))

    def test_accepts_matching_explicit_metric_unit_declaration(self):
        report = self.validator.validate("G21\nG00 X0 Y0 Z5\nG01 X10 Y10 Z0 F250")
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.motion_lines, 2)

    def test_accepts_matching_explicit_inch_unit_declaration(self):
        validator = EstlcamNCValidator(expected_unit="inch")
        report = validator.validate("G20\nG00 X0 Y0 Z0\nG01 X1 Y1 Z0 F10")
        self.assertTrue(report.ok, report.errors)

    def test_rejects_unit_declaration_conflicting_with_profile(self):
        report = self.validator.validate("G20\nG00 X0 Y0 Z5")
        self.assertFalse(report.ok)
        self.assertTrue(any("conflict" in error for error in report.errors))

    def test_rejects_unit_declaration_after_motion(self):
        report = self.validator.validate("G21\nG00 X0 Y0 Z5\nG20")
        self.assertFalse(report.ok)
        self.assertTrue(any("must precede" in error for error in report.errors))

    def test_rejects_unit_declaration_with_motion_words(self):
        report = self.validator.validate("G21 X0 Y0 Z5")
        self.assertFalse(report.ok)

    def test_profile_validator_requires_unit_declaration(self):
        from src.cam.machine_profile import build_profile_validator
        from pathlib import Path
        import json
        root = Path(__file__).resolve().parents[2]
        profile = json.loads((root / "profiles/mocnc-uno-estlcam-1.0.0.json").read_text())
        profile["units"] = {"linear": "mm", "feed": "mm/min"}
        profile["travel"] = {
            "X": {"minimum": 0, "maximum": 100},
            "Y": {"minimum": 0, "maximum": 100},
            "Z": {"minimum": -20, "maximum": 20},
        }
        profile["maximum_feed"] = 500
        validator = build_profile_validator(profile)
        self.assertFalse(validator.validate("G00 X0 Y0 Z5").ok)
        self.assertTrue(validator.validate("G21\nG90\nG00 X0 Y0 Z5").ok)

    def test_rejects_implicit_modal_motion(self):
        report = self.validator.validate("G00 X0 Y0 Z5\nX10 Y10")
        self.assertFalse(report.ok)
        self.assertTrue(any("explicit G00 or G01" in e for e in report.errors))

    def test_rejects_unknown_g_codes(self):
        for code in ("G81", "G54"):
            with self.subTest(code=code):
                self.assertFalse(self.validator.validate(f"{code} X0").ok)

    def test_supports_absolute_and_incremental_coordinate_modes(self):
        report = self.validator.validate(
            "G90\nG00 X10 Y20 Z5\nG91\nG01 X5 Y-2 Z-1 F100"
        )
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.final_position, {"X": 15.0, "Y": 18.0, "Z": 4.0})

    def test_incremental_motion_checks_resulting_position_against_limits(self):
        report = self.validator.validate(
            "G90\nG00 X990 Y20 Z5\nG91\nG01 X20 Y0 Z0 F100"
        )
        self.assertFalse(report.ok)
        self.assertTrue(any("X=1010" in error for error in report.errors))
        self.assertEqual(report.final_position, {"X": 990.0, "Y": 20.0, "Z": 5.0})

    def test_rejects_incremental_motion_when_current_axis_position_is_unknown(self):
        report = self.validator.validate("G91\nG00 X1 Y0 Z0")
        self.assertFalse(report.ok)
        self.assertTrue(any("current position is unknown" in error for error in report.errors))
        self.assertEqual(report.final_position, {})

    def test_rejects_incremental_position_overflow_without_advancing_state(self):
        validator = EstlcamNCValidator(
            expected_unit="mm", require_unit_declaration=True,
            require_coordinate_mode=True,
        )
        huge_finite = "1" + "0" * 308
        report = validator.validate(
            f"G21\nG90\nG00 X{huge_finite}\nG91\nG01 X{huge_finite} F1"
        )
        self.assertFalse(report.ok)
        self.assertTrue(any("resolved X position overflows" in error for error in report.errors))
        self.assertEqual(report.final_position, {"X": 1e308})
        self.assertEqual(report.motion_lines, 1)

    def test_profile_validator_requires_explicit_coordinate_mode(self):
        from src.cam.machine_profile import build_profile_validator
        import json
        root = Path(__file__).resolve().parents[2]
        profile = json.loads((root / "profiles/mocnc-uno-estlcam-1.0.0.json").read_text())
        profile["units"] = {"linear": "mm", "feed": "mm/min"}
        profile["travel"] = {
            "X": {"minimum": 0, "maximum": 100},
            "Y": {"minimum": 0, "maximum": 100},
            "Z": {"minimum": -20, "maximum": 20},
        }
        profile["maximum_feed"] = 500
        validator = build_profile_validator(profile)
        self.assertFalse(validator.validate("G21\nG00 X0 Y0 Z5").ok)
        self.assertTrue(validator.validate("G21\nG90\nG00 X0 Y0 Z5").ok)

    def test_rejects_coordinate_mode_command_with_motion_words(self):
        report = self.validator.validate("G90 X0 Y0 Z5")
        self.assertFalse(report.ok)
        self.assertTrue(any("must not contain motion" in error for error in report.errors))

    def test_invalid_coordinate_mode_block_does_not_change_modal_state(self):
        validator = EstlcamNCValidator(
            expected_unit="mm", require_unit_declaration=True,
            require_coordinate_mode=True,
        )
        report = validator.validate(
            "G21\nG90 S12000\nG00 X0 Y0 Z5"
        )
        self.assertFalse(report.ok)
        self.assertTrue(any("spindle word S disabled" in error for error in report.errors))
        self.assertTrue(any("explicit G90 or G91" in error for error in report.errors))

    def test_invalid_unit_block_does_not_change_modal_state(self):
        validator = EstlcamNCValidator(
            expected_unit="mm", require_unit_declaration=True,
            require_coordinate_mode=True,
        )
        report = validator.validate(
            "G21 F0\nG90\nG00 X0 Y0 Z5"
        )
        self.assertFalse(report.ok)
        self.assertTrue(any("feed F must be finite and > 0" in error for error in report.errors))
        self.assertTrue(any("explicit G20 or G21" in error for error in report.errors))

    def test_rejects_arcs_in_linear_only_mvp(self):
        self.assertFalse(self.validator.validate("G02 X10 Y10 I5 J0").ok)

    def test_rejects_multiple_g_codes_on_one_line(self):
        self.assertFalse(self.validator.validate("G00 G01 X0 Y0 Z5").ok)

    def test_rejects_rotary_axes_and_unknown_words(self):
        for line in ("G01 X0 Y0 Z0 A90", "G01 X0 Y0 Z0 T1"):
            with self.subTest(line=line):
                self.assertFalse(self.validator.validate(line).ok)

    def test_rejects_spindle_word_until_output_is_verified(self):
        self.assertFalse(self.validator.validate("G01 X10 Y10 Z0 F500 S12000").ok)

    def test_rejects_out_of_envelope_coordinate(self):
        report = self.validator.validate("G00 X1001 Y0 Z5")
        self.assertFalse(report.ok)
        self.assertTrue(any("outside configured range" in e for e in report.errors))

    def test_profile_bounded_linear_move_requires_explicit_feed(self):
        from src.cam.machine_profile import build_profile_validator
        from pathlib import Path
        import json
        root = Path(__file__).resolve().parents[2]
        profile = json.loads((root / "profiles/mocnc-uno-estlcam-1.0.0.json").read_text())
        profile["units"] = {"linear": "mm", "feed": "mm/min"}
        profile["travel"] = {
            "X": {"minimum": 0, "maximum": 100},
            "Y": {"minimum": 0, "maximum": 100},
            "Z": {"minimum": -20, "maximum": 20},
        }
        profile["maximum_feed"] = 500
        validator = build_profile_validator(profile)
        report = validator.validate("G21\nG90\nG00 X0 Y0 Z5\nG01 X10 Y10 Z0")
        self.assertFalse(report.ok)
        self.assertTrue(any("explicit feed F is required" in error for error in report.errors))
        accepted = validator.validate("G21\nG90\nG00 X0 Y0 Z5\nG01 X10 Y10 Z0 F400")
        self.assertTrue(accepted.ok, accepted.errors)

    def test_rejects_zero_or_negative_feed(self):
        for feed in ("F0", "F-1"):
            with self.subTest(feed=feed):
                self.assertFalse(self.validator.validate(f"G01 X10 Y0 Z0 {feed}").ok)

    def test_rejects_non_ascii_digits_in_nc_words(self):
        for line in ("G01 X١ Y0 Z0", "G01 X0 Y0 Z0 F١٠٠"):
            with self.subTest(line=line):
                self.assertFalse(self.validator.validate(line).ok)

    def test_rejects_decimal_or_signed_line_numbers(self):
        for line in ("N1.0 G00 X0", "N+10 G00 X0", "N-1 G00 X0"):
            with self.subTest(line=line):
                report = self.validator.validate(line)
                self.assertFalse(report.ok)
                self.assertTrue(any("line number N must be an integer" in e for e in report.errors))

    def test_rejects_numeric_overflow_in_feed_and_coordinates(self):
        for line in ("G01 X0 Y0 Z0 F" + "9" * 400,
                     "G00 X" + "9" * 400 + " Y0 Z0"):
            with self.subTest(line=line):
                self.assertFalse(self.validator.validate(line).ok)

    def test_rejects_numeric_underflow_in_feed_and_coordinates(self):
        tiny_nonzero = "0." + "0" * 400 + "1"
        for line in (f"G01 X0 Y0 Z0 F{tiny_nonzero}",
                     f"G00 X{tiny_nonzero} Y0 Z0"):
            with self.subTest(line=line):
                report = self.validator.validate(line)
                self.assertFalse(report.ok)
                self.assertTrue(any("representable" in error for error in report.errors))

    def test_rejects_empty_program(self):
        self.assertFalse(self.validator.validate("  \n ").ok)

    def test_synthetic_smoke_fixture_parses(self):
        fixture = Path(__file__).parent / "fixtures" / "linear_xyz_smoke.nc"
        report = self.validator.validate(fixture.read_text(encoding="utf-8"))
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.motion_lines, 5)

    def test_invalid_motion_does_not_partially_advance_position(self):
        program = (
            "G00 X0 Y0 Z5\n"
            "G01 X10 Y20 Z0 F500\n"
            "G01 X1001 Y30 Z-5 F500"
        )
        report = self.validator.validate(program)
        self.assertFalse(report.ok)
        self.assertEqual(report.final_position, {"X": 10.0, "Y": 20.0, "Z": 0.0})
        self.assertEqual(report.motion_lines, 2)

    def test_invalid_feed_does_not_advance_position(self):
        report = self.validator.validate(
            "G00 X0 Y0 Z5\nG01 X10 Y20 Z0 F0"
        )
        self.assertFalse(report.ok)
        self.assertEqual(report.final_position, {"X": 0.0, "Y": 0.0, "Z": 5.0})
        self.assertEqual(report.motion_lines, 1)

if __name__ == "__main__":
    unittest.main()
