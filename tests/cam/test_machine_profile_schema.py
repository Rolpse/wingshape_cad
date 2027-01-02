import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "schemas" / "cam" / "machine-profile-1.0.0.schema.json"
PROFILE_PATH = ROOT / "profiles" / "mocnc-uno-estlcam-1.0.0.json"


class MachineProfileSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.profile = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema)

    def test_reference_profile_matches_versioned_schema(self):
        self.assertEqual(list(self.validator.iter_errors(self.profile)), [])

    def test_reference_profile_keeps_unmeasured_values_unconfigured(self):
        self.assertIsNone(self.profile["controller"]["version"])
        self.assertEqual(self.profile["units"], {"linear": None, "feed": None})
        self.assertTrue(all(
            axis["minimum"] is None and axis["maximum"] is None
            for axis in self.profile["travel"].values()
        ))
        self.assertIsNone(self.profile["maximum_feed"])
        self.assertIsNone(self.profile["spindle"]["maximum_rpm"])
        self.assertFalse(self.profile["spindle"]["output_enabled"])
        self.assertEqual(
            self.profile["calibration"]["steps_per_mm"],
            {"X": None, "Y": None, "Z": None},
        )
        self.assertTrue(self.profile["operator_release_required"])

    def test_rejects_unknown_profile_properties(self):
        invalid = dict(self.profile, guessed_travel_mm=1000)
        self.assertTrue(list(self.validator.iter_errors(invalid)))

    def test_rejects_partial_axis_range(self):
        invalid = json.loads(json.dumps(self.profile))
        invalid["travel"]["X"]["minimum"] = 0
        self.assertTrue(list(self.validator.iter_errors(invalid)))

    def test_rejects_spindle_output_enablement(self):
        invalid = json.loads(json.dumps(self.profile))
        invalid["spindle"]["output_enabled"] = True
        self.assertTrue(list(self.validator.iter_errors(invalid)))


if __name__ == "__main__":
    unittest.main()
