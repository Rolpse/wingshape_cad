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


if __name__ == "__main__":
    unittest.main()
