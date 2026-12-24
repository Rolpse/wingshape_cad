import json
import unittest
from pathlib import Path

from src.cam.machine_profile import MachineProfileError
from src.cam.profiled_nc_validation import (
    build_validator_from_profile,
    load_validator_from_profile,
)


ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "config/machines/mocnc-uno-estlcam.json"


class ProfiledNCValidationTests(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads(PROFILE.read_text(encoding="utf-8"))

    def test_reference_profile_fails_closed_when_values_are_unknown(self):
        with self.assertRaisesRegex(MachineProfileError, "units are not configured"):
            build_validator_from_profile(self.profile)

    def test_file_loader_preserves_unknowns_and_fails_closed(self):
        with self.assertRaisesRegex(MachineProfileError, "units are not configured"):
            load_validator_from_profile(PROFILE)

    def test_file_loader_rejects_missing_profile(self):
        missing = ROOT / "config/machines/does-not-exist.json"
        with self.assertRaisesRegex(MachineProfileError, "cannot read machine profile"):
            load_validator_from_profile(missing)

    def test_configured_profile_builds_bounded_validator(self):
        profile = json.loads(json.dumps(self.profile))
        profile["units"] = "mm"
        profile["travel_limits"] = {
            "X": {"minimum": 0, "maximum": 300},
            "Y": {"minimum": 0, "maximum": 200},
            "Z": {"minimum": -50, "maximum": 50},
        }
        profile["maximum_feed"] = 1200

        validator = build_validator_from_profile(profile)
        report = validator.validate("G01 X10 Y20 Z0 F500")
        self.assertTrue(report.ok, report.errors)
        self.assertEqual(report.final_position, {"X": 10.0, "Y": 20.0, "Z": 0.0})

    def test_out_of_range_motion_is_rejected_without_position_update(self):
        profile = json.loads(json.dumps(self.profile))
        profile["units"] = "mm"
        profile["travel_limits"] = {
            "X": {"minimum": 0, "maximum": 100},
            "Y": {"minimum": 0, "maximum": 100},
            "Z": {"minimum": -20, "maximum": 20},
        }
        profile["maximum_feed"] = 500

        validator = build_validator_from_profile(profile)
        report = validator.validate(
            "G00 X0 Y0 Z0\nG01 X10 Y0 Z0 F200\nG01 X101 F200"
        )
        self.assertFalse(report.ok)
        self.assertEqual(
            report.final_position, {"X": 10.0, "Y": 0.0, "Z": 0.0}
        )

    def test_feed_above_profile_ceiling_is_rejected(self):
        profile = json.loads(json.dumps(self.profile))
        profile["units"] = "mm"
        profile["travel_limits"] = {
            "X": {"minimum": 0, "maximum": 100},
            "Y": {"minimum": 0, "maximum": 100},
            "Z": {"minimum": -20, "maximum": 20},
        }
        profile["maximum_feed"] = 500

        validator = build_validator_from_profile(profile)
        report = validator.validate("G01 X10 F501")
        self.assertFalse(report.ok)
        self.assertTrue(any("exceeds configured maximum" in error for error in report.errors))


if __name__ == "__main__":
    unittest.main()
