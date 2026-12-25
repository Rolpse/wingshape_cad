"""Regression tests for lossless, repeatable 0.1.0 -> 0.2.0 migration."""
import copy
import json
import unittest
from pathlib import Path

from src.domain.shape_document import (
    dumps_document,
    loads_document,
    migrate_document_0_1_to_0_2,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "examples" / "domain"


def fixture(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class ShapeDocumentMigrationPersistenceTests(unittest.TestCase):
    def test_migration_is_non_mutating_and_survives_json_round_trip(self):
        source = fixture("surfboard-0.1.json")
        outline_id = source["board"]["outline_curve_id"]
        outline = next(curve for curve in source["curves"] if curve["id"] == outline_id)
        points = [[-100, -20], [100, -20], [100, 20], [-100, 20]]
        outline["anchors"] = [
            {
                "id": f"migration-roundtrip-{index}",
                "position": point,
                "incoming_handle": point[:],
                "outgoing_handle": point[:],
                "continuity": "corner",
            }
            for index, point in enumerate(points)
        ]
        original = copy.deepcopy(source)

        migrated = migrate_document_0_1_to_0_2(source)

        # Migration must not mutate a caller-owned legacy document.
        self.assertEqual(source, original)
        self.assertEqual(migrated["schema_version"], "0.2.0")
        self.assertEqual(len(migrated["mirror_constraints"]), 1)

        encoded = dumps_document(migrated)
        loaded = loads_document(encoded)
        repeated = migrate_document_0_1_to_0_2(source)

        # Pair identity is semantic: reordering the source anchor array must not
        # regenerate constraint or pair IDs.
        reordered_source = copy.deepcopy(source)
        reordered_outline = next(
            curve for curve in reordered_source["curves"]
            if curve["id"] == reordered_source["board"]["outline_curve_id"]
        )
        reordered_outline["anchors"].reverse()
        reordered = migrate_document_0_1_to_0_2(reordered_source)

        # Persisted identities and migration warnings must survive serialization.
        self.assertEqual(loaded["mirror_constraints"], migrated["mirror_constraints"])
        self.assertEqual(
            loaded["derived"]["validation"], migrated["derived"]["validation"]
        )
        self.assertEqual(loaded["curves"], migrated["curves"])
        self.assertEqual(
            repeated["mirror_constraints"], migrated["mirror_constraints"]
        )
        self.assertEqual(
            reordered["mirror_constraints"], migrated["mirror_constraints"]
        )


class MigrationToleranceValidationTests(unittest.TestCase):
    def test_migration_rejects_malformed_legacy_anchor_before_inference(self):
        document = fixture("surfboard-0.1.json")
        outline_id = document["board"]["outline_curve_id"]
        outline = next(curve for curve in document["curves"] if curve["id"] == outline_id)
        del outline["anchors"][0]["incoming_handle"]

        with self.assertRaisesRegex(ValueError, "source schema 0.1.0 document is invalid"):
            migrate_document_0_1_to_0_2(document)

    def test_migration_rejects_boolean_tolerance(self):
        document = fixture("surfboard-0.1.json")
        with self.assertRaisesRegex(ValueError, "finite non-negative number"):
            migrate_document_0_1_to_0_2(document, residual_tolerance_mm=True)

    def test_migration_rejects_non_numeric_tolerance(self):
        document = fixture("surfboard-0.1.json")
        with self.assertRaisesRegex(ValueError, "finite non-negative number"):
            migrate_document_0_1_to_0_2(document, residual_tolerance_mm="0.01")


    def test_asymmetric_legacy_outline_is_preserved_without_inferred_constraint(self):
        document = fixture("surfboard-0.1.json")
        outline_id = document["board"]["outline_curve_id"]
        outline = next(curve for curve in document["curves"] if curve["id"] == outline_id)
        points = [[-120.0, -18.0], [95.0, -24.0], [130.0, 31.0], [-80.0, 22.0]]
        outline["anchors"] = [
            {
                "id": f"asymmetric-legacy-{index}",
                "position": point,
                "incoming_handle": point[:],
                "outgoing_handle": point[:],
                "continuity": "corner",
            }
            for index, point in enumerate(points)
        ]
        original_anchors = copy.deepcopy(outline["anchors"])

        migrated = migrate_document_0_1_to_0_2(document)

        migrated_outline = next(
            curve for curve in migrated["curves"] if curve["id"] == outline_id
        )
        self.assertEqual(migrated_outline["anchors"], original_anchors)
        self.assertEqual(migrated["mirror_constraints"], [])
        self.assertTrue(
            any(
                warning.get("code") == "MIRROR_NOT_INFERRED"
                for warning in migrated["derived"]["validation"]
            )
        )


if __name__ == "__main__":
    unittest.main()
