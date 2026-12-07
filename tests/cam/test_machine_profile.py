import json
import unittest
import jsonschema
from pathlib import Path

from src.cam.machine_profile import MachineProfile, MachineProfileError


PROFILE = Path(__file__).parents[2] / "config" / "machines" / "mocnc-uno-estlcam.json"


class MachineProfileTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(PROFILE.read_text(encoding="utf-8"))


    def test_reference_profile_conforms_to_published_json_schema(self):
        schema_path = PROFILE.parents[2] / "schemas" / "cam" / "machine-profile-1.0.0.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        jsonschema.Draft202012Validator.check_schema(schema)
        jsonschema.validate(self.data, schema)

    def test_json_schema_rejects_unknown_fields_and_partial_axis_limits(self):
        schema_path = PROFILE.parents[2] / "schemas" / "cam" / "machine-profile-1.0.0.schema.json"
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        invalid = json.loads(json.dumps(self.data))
        invalid["unexpected"] = True
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(invalid, schema)
        invalid = json.loads(json.dumps(self.data))
        invalid["travel"]["X"]["minimum"] = 0
        with self.assertRaises(jsonschema.ValidationError):
            jsonschema.validate(invalid, schema)

    def test_reference_profile_keeps_unknown_values_unconfigured(self):
        profile = MachineProfile.load(PROFILE)
        self.assertEqual(profile.machine_id, "mocnc-uno-estlcam")
        self.assertEqual(profile.linear_unit, None)
        self.assertFalse(profile.envelope_configured)
        self.assertTrue(all(v.minimum is None and v.maximum is None for v in profile.travel.values()))
        self.assertIsNone(profile.maximum_feed)
        self.assertFalse(profile.spindle_configured)
        self.assertIsNone(profile.estlcam_version)

    def test_configured_measured_limits_are_accepted(self):
        self.data["units"] = {"linear": "mm", "feed": "mm/min"}
        self.data["travel"]["X"] = {"minimum": 0, "maximum": 1000}
        self.data["travel"]["Y"] = {"minimum": -10, "maximum": 500}
        self.data["travel"]["Z"] = {"minimum": -80, "maximum": 50}
        profile = MachineProfile.from_dict(self.data)
        self.assertTrue(profile.envelope_configured)

    def test_partial_or_reversed_axis_limits_fail_closed(self):
        for limits in ({"minimum": 0, "maximum": None}, {"minimum": 10, "maximum": 0}):
            with self.subTest(limits=limits):
                self.data["travel"]["X"] = limits
                with self.assertRaises(MachineProfileError):
                    MachineProfile.from_dict(self.data)

    def test_feed_unit_requires_explicit_linear_unit(self):
        self.data["units"] = {"linear": None, "feed": "mm/min"}
        with self.assertRaises(MachineProfileError):
            MachineProfile.from_dict(self.data)

    def test_huge_integer_profile_value_fails_with_profile_error(self):
        self.data["motion"]["maximum_feed"] = 10 ** 10000
        with self.assertRaises(MachineProfileError):
            MachineProfile.from_dict(self.data)

    def test_duplicate_json_keys_are_rejected(self):
        import tempfile
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"schema_version":"1.0.0","schema_version":"1.0.0"}', encoding="utf-8")
            with self.assertRaises(MachineProfileError):
                MachineProfile.load(path)

    def test_unknown_units_and_non_finite_feed_rejected(self):
        self.data["units"]["linear"] = "unknown"
        with self.assertRaises(MachineProfileError):
            MachineProfile.from_dict(self.data)
        self.data = json.loads(PROFILE.read_text(encoding="utf-8"))
        self.data["motion"]["maximum_feed"] = float("nan")
        with self.assertRaises(MachineProfileError):
            MachineProfile.from_dict(self.data)

    def test_unverified_spindle_cannot_be_configured(self):
        self.data["spindle"]["maximum_rpm"] = 12000
        with self.assertRaises(MachineProfileError):
            MachineProfile.from_dict(self.data)

    def test_operator_release_cannot_be_disabled(self):
        self.data["safety"]["operator_release_required"] = False
        with self.assertRaises(MachineProfileError):
            MachineProfile.from_dict(self.data)

    def test_unknown_schema_fields_are_rejected(self):
        self.data["travel"]["A"] = {"minimum": 0, "maximum": 10}
        with self.assertRaises(MachineProfileError):
            MachineProfile.from_dict(self.data)

    def test_profile_builds_fail_closed_validator_when_limits_unknown(self):
        report = MachineProfile.load(PROFILE).build_validator().validate("G00 X0 Y0 Z5")
        self.assertTrue(report.ok, report.errors)
        self.assertTrue(any("Units are not encoded" in w for w in report.warnings))
        self.assertTrue(any("Full XYZ travel-envelope" in w for w in report.warnings))
        self.assertTrue(any("not Estlcam simulation" in w for w in report.warnings))

    def test_profile_feed_ceiling_is_enforced_when_measured(self):
        self.data["units"] = {"linear": "mm", "feed": "mm/min"}
        self.data["travel"] = {
            "X": {"minimum": 0, "maximum": 1000},
            "Y": {"minimum": 0, "maximum": 500},
            "Z": {"minimum": -100, "maximum": 100},
        }
        self.data["motion"]["maximum_feed"] = 1500
        report = MachineProfile.from_dict(self.data).build_validator().validate(
            "G01 X10 Y10 Z0 F1501"
        )
        self.assertFalse(report.ok)
        self.assertTrue(any("exceeds configured maximum" in e for e in report.errors))

    def test_profile_never_enables_spindle_words_without_rpm_validator(self):
        self.data["spindle"]["configured"] = True
        profile = MachineProfile.from_dict(self.data)
        report = profile.build_validator().validate("G01 X10 Y10 Z0 F100 S500")
        self.assertFalse(report.ok)
        self.assertTrue(any("spindle word S disabled" in e for e in report.errors))


if __name__ == "__main__":
    unittest.main()
