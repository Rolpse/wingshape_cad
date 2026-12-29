import copy
import json
import unittest
from pathlib import Path

from src.domain.outline_editor_adapter import merge_outline_into_shape_document
from src.domain.shape_document import dumps_document, loads_document

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = json.loads((ROOT / "examples/domain/wingfoil-board-0.1.json").read_text(encoding="utf-8"))


def symmetric_outline():
    return {
        "document_type": "surfwing.outline",
        "schema_version": "0.2.0",
        "name": "Mirror persistence regression",
        "units": "mm",
        "closed": True,
        "length_mm": 1600,
        "width_mm": 520,
        "anchors": [
            {"id": "nose", "position": [0, -800], "incoming_handle": [0, -800], "outgoing_handle": [0, -800], "continuity": "corner"},
            {"id": "starboard", "position": [260, 0], "incoming_handle": [260, -500], "outgoing_handle": [260, 500], "continuity": "symmetric"},
            {"id": "tail", "position": [0, 800], "incoming_handle": [0, 800], "outgoing_handle": [0, 800], "continuity": "corner"},
            {"id": "port", "position": [-260, 0], "incoming_handle": [-260, 500], "outgoing_handle": [-260, -500], "continuity": "symmetric"},
        ],
    }


class OutlineEditorMirrorPersistenceTests(unittest.TestCase):
    def test_adapter_emits_v02_and_mirror_ids_survive_json_round_trip(self):
        template = copy.deepcopy(TEMPLATE)
        document = merge_outline_into_shape_document(symmetric_outline(), template)

        self.assertEqual(document["schema_version"], "0.2.0")
        self.assertEqual(len(document["mirror_constraints"]), 1)
        constraint = document["mirror_constraints"][0]
        self.assertEqual(constraint["axis"], {"type": "board_centerline_y0"})
        self.assertTrue(constraint["enabled"])
        self.assertEqual(len(constraint["centerline_anchor_ids"]), 2)
        self.assertEqual(len(constraint["anchor_pairs"]), 1)

        loaded = loads_document(dumps_document(document))
        self.assertEqual(loaded["mirror_constraints"], document["mirror_constraints"])

    def test_adapter_keeps_asymmetric_outline_without_inventing_mirror_pairs(self):
        outline = symmetric_outline()
        outline["anchors"][1]["position"] = [250, 0]
        outline["anchors"][1]["incoming_handle"] = [250, -500]
        outline["anchors"][1]["outgoing_handle"] = [250, 500]
        document = merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))

        self.assertEqual(document["schema_version"], "0.2.0")
        self.assertEqual(document["mirror_constraints"], [])
        self.assertTrue(any(
            warning.get("code") == "MIRROR_NOT_INFERRED"
            for warning in document["derived"]["validation"]
        ))


    def test_adapter_preserves_explicit_editor_constraint_ids(self):
        import uuid

        outline = symmetric_outline()
        outline["mirror_constraints"] = [{
            "id": "browser-constraint-2026-01",
            "enabled": True,
            "revision": 4,
            "axis": {"type": "board_centerline_y0"},
            "centerline_anchor_ids": ["nose", "tail"],
            "anchor_pairs": [{
                "id": "browser-pair-2026-01",
                "left_anchor_id": "port",
                "right_anchor_id": "starboard",
            }],
        }]

        document = merge_outline_into_shape_document(
            outline, copy.deepcopy(TEMPLATE)
        )
        constraint = document["mirror_constraints"][0]
        self.assertEqual(constraint["id"], "browser-constraint-2026-01")
        self.assertEqual(constraint["revision"], 4)
        self.assertEqual(
            constraint["anchor_pairs"][0]["id"], "browser-pair-2026-01"
        )
        expected_ids = {
            anchor_id: "outline-anchor-" + str(
                uuid.uuid5(uuid.NAMESPACE_URL, "surfwing-outline:" + anchor_id)
            )
            for anchor_id in ("nose", "tail")
        }
        self.assertEqual(
            constraint["centerline_anchor_ids"],
            [expected_ids["nose"], expected_ids["tail"]],
        )
        loaded = loads_document(dumps_document(document))
        self.assertEqual(loaded["mirror_constraints"], document["mirror_constraints"])


if __name__ == "__main__":
    unittest.main()
