import json
import tempfile
import unittest
from pathlib import Path

from src.cam.machine_profile import (
    MachineProfileError,
    build_profile_validator,
    load_machine_profile,
)


ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "profiles" / "mocnc-uno-estlcam-1.0.0.json"
SCHEMA = ROOT / "schemas" / "cam" / "machine-profile-1.0.0.schema.json"


class MachineProfileLoaderTests(unittest.TestCase):
    def setUp(self):
        self.profile = load_machine_profile(PROFILE, SCHEMA)

    def test_load_preserves_all_unconfigured_machine_values(self):
        self.assertIsNone(self.profile["units"]["linear"])
        self.assertIsNone(self.profile["travel"]["X"]["minimum"])
        self.assertIsNone(self.profile["maximum_feed"])
        self.assertIsNone(self.profile["spindle"]["maximum_rpm"])

    def test_rejects_duplicate_json_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"schema_version":"1.0.0","schema_version":"1.0.0"}', encoding="utf-8")
            with self.assertRaisesRegex(MachineProfileError, "duplicate JSON key"):
                load_machine_profile(path, SCHEMA)

    def test_rejects_non_standard_json_numbers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nan.json"
            path.write_text('{"value":NaN}', encoding="utf-8")
            with self.assertRaisesRegex(MachineProfileError, "non-standard JSON"):
                load_machine_profile(path, SCHEMA)

    def test_rejects_mismatched_units(self):
        configured = json.loads(json.dumps(self.profile))
        configured["units"] = {"linear": "mm", "feed": "inch/min"}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "mismatch.json"
            path.write_text(json.dumps(configured), encoding="utf-8")
            with self.assertRaisesRegex(MachineProfileError, "units must both be configured"):
                load_machine_profile(path, SCHEMA)

    def test_does_not_build_validator_from_unconfigured_reference_profile(self):
        with self.assertRaisesRegex(MachineProfileError, "units are not configured"):
            build_profile_validator(self.profile)

    def test_builds_bounded_validator_only_from_complete_explicit_values(self):
        configured = json.loads(json.dumps(self.profile))
        configured["units"] = {"linear": "mm", "feed": "mm/min"}
        configured["travel"] = {
            "X": {"minimum": 0, "maximum": 100},
            "Y": {"minimum": 0, "maximum": 100},
            "Z": {"minimum": -20, "maximum": 20},
        }
        configured["maximum_feed"] = 500
        validator = build_profile_validator(configured)
        report = validator.validate("G21\nG90\nG00 X0 Y0 Z5\nG01 X10 Y10 Z0 F400")
        self.assertTrue(report.ok, report.errors)
        self.assertFalse(validator.validate("G21\nG90\nG00 X0 Y0 Z5\nG01 X10 Y10 Z0 F501").ok)


if __name__ == "__main__":
    unittest.main()
