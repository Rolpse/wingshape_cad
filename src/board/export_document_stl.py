"""Export a validated Shape Document directly to a binary STL mesh.

This is the first end-to-end file-output bridge from the persisted board
Document loft. It exports a triangulated mesh, not a B-rep or STEP solid.
"""
from __future__ import annotations

import argparse
import json
import math
import struct
from pathlib import Path
from typing import Any

from src.board.document_loft import generate_board_mesh_from_document


def write_binary_stl(mesh: Any, path: str | Path, name: str = "SurfWing CAD board") -> None:
    """Write a finite, binary STL from a closed SectionLoftMesh."""
    if not getattr(mesh, "is_watertight", False):
        raise ValueError("refusing STL export: mesh is not watertight")
    volume = mesh.signed_volume_mm3()
    if not math.isfinite(volume) or volume <= 0:
        raise ValueError("refusing STL export: mesh must have positive finite signed volume")
    if not mesh.faces or len(mesh.faces) > 0xFFFFFFFF:
        raise ValueError("refusing STL export: triangle count is empty or exceeds binary STL limits")

    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    header = name.encode("ascii", errors="replace")[:80].ljust(80, b" ")
    with destination.open("wb") as stream:
        stream.write(header)
        stream.write(struct.pack("<I", len(mesh.faces)))
        for face in mesh.faces:
            if len(face) != 3:
                raise ValueError("refusing STL export: every face must be a triangle")
            p, q, r = (mesh.vertices[index] for index in face)
            values = (*p, *q, *r)
            if not all(math.isfinite(value) for value in values):
                raise ValueError("refusing STL export: mesh contains non-finite vertex coordinates")
            ux, uy, uz = q[0] - p[0], q[1] - p[1], q[2] - p[2]
            vx, vy, vz = r[0] - p[0], r[1] - p[1], r[2] - p[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            norm = math.sqrt(nx * nx + ny * ny + nz * nz)
            if norm:
                nx, ny, nz = nx / norm, ny / norm, nz / norm
            stream.write(struct.pack("<12fH", nx, ny, nz, *p, *q, *r, 0))


def export_document_stl(
    document: dict[str, Any],
    output_path: str | Path,
    *,
    lateral_samples: int = 48,
    longitudinal_samples_per_interval: int = 2,
) -> Any:
    """Validate, loft and export a board Shape Document; return the mesh."""
    mesh = generate_board_mesh_from_document(
        document,
        lateral_samples=lateral_samples,
        longitudinal_samples_per_interval=longitudinal_samples_per_interval,
    )
    write_binary_stl(mesh, output_path, str(document.get("name") or "SurfWing CAD board"))
    return mesh


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate a closed binary STL from a validated SurfWing board Shape Document."
    )
    parser.add_argument("shape_document", type=Path, help="Shape Document JSON (v0.1.0)")
    parser.add_argument("--output", type=Path, required=True, help="binary STL output path")
    parser.add_argument("--lateral-samples", type=int, default=48)
    parser.add_argument("--longitudinal-samples-per-interval", type=int, default=2)
    args = parser.parse_args()

    document = json.loads(args.shape_document.read_text(encoding="utf-8"))
    mesh = export_document_stl(
        document,
        args.output,
        lateral_samples=args.lateral_samples,
        longitudinal_samples_per_interval=args.longitudinal_samples_per_interval,
    )
    print(
        f"STL written: {args.output} | triangles={len(mesh.faces)} | "
        f"volume={mesh.volume_litres:.3f} L | watertight={mesh.is_watertight}"
    )


if __name__ == "__main__":
    main()
