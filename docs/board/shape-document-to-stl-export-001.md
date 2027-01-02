# Shape Document to STL export

A validated SurfWing board Shape Document can now be converted directly to a closed binary STL using the analytic section-loft path.

From the repository root:

```bash
python -m src.board.export_document_stl build/board-shape.json \\
  --output build/board.stl \\
  --lateral-samples 48 \\
  --longitudinal-samples-per-interval 2
```

The command validates the Shape Document, builds the analytic section loft, checks that the mesh is watertight and has positive finite signed volume, and then writes binary STL. The output is a triangle mesh; it is not a B-rep, NURBS surface, STEP model or CAM toolpath.

The exporter deliberately refuses non-watertight meshes, inverted/zero-volume meshes and non-finite vertex coordinates. A successful export is a software geometry check only. It does not certify geometric accuracy against the outline, tip shape, laminate thickness, CNC setup or machining safety.
