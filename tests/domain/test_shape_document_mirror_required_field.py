"""Mirror-constraint presence is a semantic v0.2 contract, not only a JSON Schema rule."""
import copy
import json
import unittest
from pathlib import Path

from src.domain.shape_document import validate_document

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "examples" / "domain"


class MirrorConstraintPresenceTests(unittest.TestCase):
    def test_v02_requires_mirror_constraints_even_without_json_schema_dependency(self):
        document = json.loads(
            (FIXTURES / "wingfoil-board-0.1.json").read_text(encoding="utf-8")
        )
        document["schema_version"] = "0.2.0"
        document["mirror_constraints"] = []
        self.assertEqual(validate_document(document, use_json_schema=False), [])

        missing = copy.deepcopy(document)
        del missing["mirror_constraints"]
        errors = validate_document(missing, use_json_schema=False)

        self.assertTrue(
            any("mirror_constraints is required for schema 0.2.0" in error for error in errors),
            errors,
        )


    def test_v02_rejects_non_string_mirror_ids_without_crashing(self):
        document = json.loads(
            (FIXTURES / "wingfoil-board-0.1.json").read_text(encoding="utf-8")
        )
        document["schema_version"] = "0.2.0"
        anchors = document["curves"][0]["anchors"]
        document["mirror_constraints"] = [{
            "id": ["not", "a", "stable", "id"],
            "curve_id": document["board"]["outline_curve_id"],
            "enabled": False,
            "revision": 0,
            "axis": {"type": "board_centerline_y0"},
            "centerline_anchor_ids": [],
            "anchor_pairs": [{
                "id": {"invalid": "pair-id"},
                "left_anchor_id": anchors[0]["id"],
                "right_anchor_id": anchors[-1]["id"],
            }],
        }]

        errors = validate_document(document, use_json_schema=False)

        self.assertTrue(any("stable string id" in error for error in errors), errors)


    def test_v02_rejects_malformed_pair_collections_and_anchor_references_without_jsonschema(self):
        document = json.loads(
            (FIXTURES / "wingfoil-board-0.1.json").read_text(encoding="utf-8")
        )
        document["schema_version"] = "0.2.0"
        anchors = document["curves"][0]["anchors"]
        document["mirror_constraints"] = [{
            "id": "mirror-malformed-collections",
            "curve_id": document["board"]["outline_curve_id"],
            "enabled": False,
            "revision": 0,
            "axis": {"type": "board_centerline_y0"},
            "centerline_anchor_ids": {"not": "an array"},
            "anchor_pairs": [{
                "id": "pair-malformed-reference",
                "left_anchor_id": [anchors[0]["id"]],
                "right_anchor_id": anchors[-1]["id"],
            }],
        }]

        errors = validate_document(document, use_json_schema=False)

        self.assertTrue(any("centerline_anchor_ids must be an array" in error for error in errors), errors)
        self.assertTrue(any("partner references must be non-empty string anchor IDs" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
