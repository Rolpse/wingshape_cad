import json
import math
import struct
import tempfile
import unittest
from pathlib import Path

from src.board.export_document_stl import export_document_stl, write_binary_stl

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "examples" / "domain" / "wingfoil-board-0.1.json"


class DocumentStlExportTests(unittest.TestCase):
    def load_document(self):
        return json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_shape_document_exports_closed_binary_stl(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "nested" / "board.stl"
            mesh = export_document_stl(
                self.load_document(),
                output,
                lateral_samples=24,
                longitudinal_samples_per_interval=2,
            )
            data = output.read_bytes()
            triangle_count = struct.unpack_from("<I", data, 80)[0]
            self.assertEqual(len(data), 84 + triangle_count * 50)
            self.assertEqual(triangle_count, len(mesh.faces))
            self.assertTrue(mesh.is_watertight)
            self.assertGreater(mesh.signed_volume_mm3(), 0)
            self.assertGreater(mesh.volume_litres, 0)
            first = struct.unpack_from("<12fH", data, 84)
            self.assertTrue(all(math.isfinite(value) for value in first[:12]))

    def test_invalid_document_does_not_create_stl(self):
        document = self.load_document()
        document["board"]["stations"][0]["width_mm"] = -10
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "invalid.stl"
            with self.assertRaises(ValueError):
                export_document_stl(document, output)
            self.assertFalse(output.exists())

    def test_non_watertight_mesh_is_rejected(self):
        class BrokenMesh:
            is_watertight = False
            faces = ((0, 1, 2),)
            vertices = ((0, 0, 0), (1, 0, 0), (0, 1, 0))

            def signed_volume_mm3(self):
                return 1.0

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "not watertight"):
                write_binary_stl(BrokenMesh(), Path(directory) / "broken.stl")

    def test_non_positive_signed_volume_is_rejected(self):
        class InvertedMesh:
            is_watertight = True
            faces = ((0, 1, 2),)
            vertices = ((0, 0, 0), (1, 0, 0), (0, 1, 0))

            def signed_volume_mm3(self):
                return -1.0

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "positive finite signed volume"):
                write_binary_stl(InvertedMesh(), Path(directory) / "inverted.stl")


if __name__ == "__main__":
    unittest.main()
