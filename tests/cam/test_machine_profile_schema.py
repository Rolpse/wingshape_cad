import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "config/machines/mocnc-uno-estlcam.json"
SCHEMA = ROOT / "schemas/cam/machine-profile-1.0.0.schema.json"


class MOCNCProfileSchemaTests(unittest.TestCase):
    def setUp(self):
        self.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        self.profile = json.loads(PROFILE.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(self.schema)
        self.validator = Draft202012Validator(self.schema)

    def test_reference_profile_is_valid_and_unconfigured(self):
        self.assertEqual(list(self.validator.iter_errors(self.profile)), [])
        self.assertIsNone(self.profile["units"])
        self.assertEqual(self.profile["travel_limits"], {"X": None, "Y": None, "Z": None})
        self.assertIsNone(self.profile["maximum_feed"])
        self.assertIsNone(self.profile["spindle"]["maximum_rpm"])
        self.assertFalse(self.profile["calibration"]["work_zero_verified"])

    def test_unknown_fields_fail_closed(self):
        candidate = dict(self.profile, invented_machine_limit=9999)
        self.assertTrue(list(self.validator.iter_errors(candidate)))

    def test_partial_axis_limits_are_rejected(self):
        candidate = json.loads(json.dumps(self.profile))
        candidate["travel_limits"]["X"] = {"minimum": 0, "maximum": 100}
        self.assertTrue(list(self.validator.iter_errors(candidate)))

    def test_invalid_axis_identity_is_rejected(self):
        candidate = json.loads(json.dumps(self.profile))
        candidate["machine"]["axes"] = ["X", "Y", "A"]
        self.assertTrue(list(self.validator.iter_errors(candidate)))


if __name__ == "__main__":
    unittest.main()
