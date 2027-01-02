# SurfWing CAD v0.1
## Goal
Interactive wingfoil board design (1600 x 520 mm starter) with editable outline and rocker, 3D preview, volume and watertight STL export. CNC machining remains operator-approved, not part of v0.1.
## Delivery order
1. Inspect existing domain model, sections and mesh; establish one canonical document-to-mesh adapter and regression tests.
2. Build 2D editor with control point dragging, numeric dimensions, undo/redo and validation.
3. Integrate section interpolation and loft; preview mesh and report volume.
4. Add 3D orbit view and STL export; verify watertightness and positive volume.
5. End-to-end test: load starter, edit, save/reload, export, validate mesh.
## Agent workflow
Work on small feature branches, one task per PR. Read existing contracts first; preserve compatibility. Run python -m unittest discover -v after changes. Report actual results, never claim unrun tests passed. No direct pushes to main or automatic merges. Stop for review on ambiguous geometry or destructive changes.
## Deferred
CFD, scan-to-CAD, full CAM, machine-specific NC generation and STEP export. Keep existing prototypes intact.
## Acceptance
A user can edit a starter board in 2D, see a corresponding 3D mesh, save and reopen the document, and export a validated STL. Geometry tests cover symmetry, bounds, invalid inputs, watertightness and positive volume. Manual UI smoke test required.
## Status
Planning baseline only. Existing prototypes and tests are described in README; integration and UI remain to be verified.
