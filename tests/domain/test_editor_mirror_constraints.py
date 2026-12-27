import copy
import json
import unittest
import uuid
from pathlib import Path

from src.domain.editor_mirror_constraints import (
    apply_editor_mirror_constraints,
    merge_outline_with_editor_mirror_constraints,
)
from src.domain.outline_editor_adapter import merge_outline_into_shape_document
from src.domain.shape_document import dumps_document, loads_document

ROOT = Path(__file__).resolve().parents[2]
TEMPLATE = json.loads((ROOT / "examples/domain/wingfoil-board-0.1.json").read_text(encoding="utf-8"))


def _outline():
    return {
        "document_type": "surfwing.outline",
        "schema_version": "0.2.0",
        "name": "Explicit mirror record test",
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


def _anchor_id_map():
    return {
        source: "outline-anchor-" + str(uuid.uuid5(uuid.NAMESPACE_URL, "surfwing-outline:" + source))
        for source in ("nose", "starboard", "tail", "port")
    }


class EditorMirrorConstraintTranslationTests(unittest.TestCase):
    def _document_and_records(self):
        outline = _outline()
        document = merge_outline_into_shape_document(outline, copy.deepcopy(TEMPLATE))
        ids = _anchor_id_map()
        records = [{
            "id": "editor-mirror-constraint-7",
            "enabled": True,
            "revision": 7,
            "axis": {"type": "board_centerline_y0"},
            "centerline_anchor_ids": ["nose", "tail"],
            "anchor_pairs": [{
                "id": "editor-mirror-pair-42",
                "left_anchor_id": "port",
                "right_anchor_id": "starboard",
            }],
        }]
        return document, ids, records

    def test_explicit_editor_ids_and_revision_survive_document_json_round_trip(self):
        document, ids, records = self._document_and_records()
        curve_id = document["board"]["outline_curve_id"]
        translated = apply_editor_mirror_constraints(document, records, ids, curve_id)
        constraint = translated["mirror_constraints"][0]
        self.assertEqual(constraint["id"], "editor-mirror-constraint-7")
        self.assertEqual(constraint["revision"], 7)
        self.assertEqual(constraint["anchor_pairs"][0]["id"], "editor-mirror-pair-42")
        self.assertEqual(constraint["centerline_anchor_ids"], [ids["nose"], ids["tail"]])
        loaded = loads_document(dumps_document(translated))
        self.assertEqual(loaded["mirror_constraints"], translated["mirror_constraints"])

    def test_unknown_editor_anchor_reference_is_rejected(self):
        document, ids, records = self._document_and_records()
        records[0]["anchor_pairs"][0]["right_anchor_id"] = "missing-anchor"
        with self.assertRaisesRegex(ValueError, "unknown editor anchor"):
            apply_editor_mirror_constraints(document, records, ids, document["board"]["outline_curve_id"])

    def test_noncanonical_axis_is_rejected(self):
        document, ids, records = self._document_and_records()
        records[0]["axis"] = {"type": "board_centerline_x0"}
        with self.assertRaisesRegex(ValueError, "axis must be board_centerline_y0"):
            apply_editor_mirror_constraints(document, records, ids, document["board"]["outline_curve_id"])


    def test_outline_import_preserves_explicit_editor_constraint_and_pair_ids(self):
        outline = _outline()
        outline["mirror_constraints"] = [{
            "id": "browser-constraint-stable",
            "enabled": True,
            "revision": 12,
            "axis": {"type": "board_centerline_y0"},
            "centerline_anchor_ids": ["nose", "tail"],
            "anchor_pairs": [{
                "id": "browser-pair-stable",
                "left_anchor_id": "port",
                "right_anchor_id": "starboard",
            }],
        }]
        imported = merge_outline_with_editor_mirror_constraints(
            outline, copy.deepcopy(TEMPLATE)
        )
        constraint = imported["mirror_constraints"][0]
        self.assertEqual(constraint["id"], "browser-constraint-stable")
        self.assertEqual(constraint["revision"], 12)
        self.assertEqual(constraint["anchor_pairs"][0]["id"], "browser-pair-stable")
        self.assertEqual(
            constraint["centerline_anchor_ids"],
            [_anchor_id_map()["nose"], _anchor_id_map()["tail"]],
        )
        loaded = loads_document(dumps_document(imported))
        self.assertEqual(loaded["mirror_constraints"], imported["mirror_constraints"])


if __name__ == "__main__":
    unittest.main()
