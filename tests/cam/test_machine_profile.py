import json
import unittest
from pathlib import Path

from src.cam.machine_profile import MachineProfile, MachineProfileError


PROFILE = Path(__file__).parents[2] / "config" / "machines" / "mocnc-uno-estlcam.json"


class MachineProfileTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(PROFILE.read_text(encoding="utf-8"))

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


if __name__ == "__main__":
    unittest.main()
