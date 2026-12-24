import json
import tempfile
import unittest
from pathlib import Path

from src.cam.machine_profile import (
    MachineProfileError,
    load_machine_profile,
    validate_machine_profile,
)


ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "config/machines/mocnc-uno-estlcam.json"


class MachineProfileLoaderTests(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads(PROFILE.read_text(encoding="utf-8"))

    def test_loads_reference_profile_without_inventing_values(self):
        loaded = load_machine_profile(PROFILE)
        self.assertIsNone(loaded["units"])
        self.assertEqual(loaded["travel_limits"], {"X": None, "Y": None, "Z": None})
        self.assertIsNone(loaded["maximum_feed"])
        self.assertEqual(loaded["calibration"]["steps_per_unit"],
                         {"X": None, "Y": None, "Z": None})

    def test_rejects_reversed_axis_limits(self):
        candidate = json.loads(json.dumps(self.profile))
        candidate["travel_limits"] = {
            axis: {"minimum": 10, "maximum": -10} for axis in ("X", "Y", "Z")
        }
        with self.assertRaisesRegex(MachineProfileError, "minimum < maximum"):
            validate_machine_profile(candidate)

    def test_rejects_non_finite_feed_from_json_number(self):
        candidate = json.loads(json.dumps(self.profile))
        candidate["maximum_feed"] = 1e999
        with self.assertRaises(MachineProfileError):
            validate_machine_profile(candidate)

    def test_rejects_non_finite_axis_limits(self):
        candidate = json.loads(json.dumps(self.profile))
        candidate["travel_limits"] = {
            axis: {"minimum": -1e999, "maximum": 1} for axis in ("X", "Y", "Z")
        }
        with self.assertRaises(MachineProfileError):
            validate_machine_profile(candidate)

    def test_rejects_partial_xyz_limits_even_if_schema_changes(self):
        candidate = json.loads(json.dumps(self.profile))
        candidate["travel_limits"]["X"] = {"minimum": 0, "maximum": 10}
        with self.assertRaises(MachineProfileError):
            validate_machine_profile(candidate)

    def test_rejects_duplicate_top_level_profile_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.json"
            path.write_text('{"schema_version":"1.0.0","schema_version":"1.0.0"}',
                            encoding="utf-8")
            with self.assertRaisesRegex(MachineProfileError, "duplicate JSON object key"):
                load_machine_profile(path)

    def test_rejects_duplicate_nested_profile_keys(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate-nested.json"
            path.write_text(
                '{"machine":{"id":"MOCNC","id":"OTHER"}}',
                encoding="utf-8",
            )
            with self.assertRaisesRegex(MachineProfileError, "duplicate JSON object key"):
                load_machine_profile(path)

    def test_rejects_non_standard_json_constants(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nonstandard.json"
            path.write_text('{"maximum_feed":NaN}', encoding="utf-8")
            with self.assertRaisesRegex(MachineProfileError, "non-standard JSON"):
                load_machine_profile(path)

    def test_invalid_json_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "broken.json"
            path.write_text("{", encoding="utf-8")
            with self.assertRaisesRegex(MachineProfileError, "cannot read"):
                load_machine_profile(path)


if __name__ == "__main__":
    unittest.main()
