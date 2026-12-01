# Interactive outline editor → analytic loft integration gate 001

**Status:** PR-branch milestone verified by CI; integration into `main` is pending  
**Repository:** `Rolpse/wingshape_cad`  
**Date:** 2026-11-29  
**Scope:** review the standalone planform editor, Shape Document adapter and the first adapter-to-loft cross-path regression. This is not surface-kernel acceptance and does not unlock CAM.

## Repository checkpoint

- Current `main`: `8c60ec291fa282e69cd02415c1f4269c6f84a441`; latest main CI run #178 succeeded and ran **75 Python tests**. This includes the four `tests.board.test_section_mesh` tests for closure/volume, asymmetric lofting, invalid station order and sample count.
- PR #11: `feature/interactive-board-outline-editor`, head `dc7f9f35f64bd25732816613f2980ac8aadda6dc`; still **Draft**, open, unmerged, currently mergeable according to GitHub. It is **53 commits ahead and 4 behind** current main (diverged compare).
- PR #11 CI run #182 succeeded on its current head: **83 Python tests passed** and **17 Node tests passed**. Run #173 previously failed due to exact floating-point comparison; the regression now uses a 9-decimal tolerance.
- PR #11's latest correction removes invalid full-outline nose/tail boundary IDs and uses non-geometric custom end-condition markers with role/status metadata. Actual nose/tail boundary curves remain unextracted.
- PR #2 is open, not mergeable, and diverged **25 ahead / 63 behind** current main. PR #6 is Draft, not mergeable, and diverged **4 ahead / 61 behind**. Issue #3 Python/C++ source-of-truth remains undecided. Issue #12 mirror-constraint persistence is still unimplemented.

## Verified changes in PR #11

- Standalone closed planform Bézier editor, millimetre coordinates, stable anchor IDs, two handles and Corner/Smooth/Symmetric modes.
- Geometric planform symmetry, mirrored insertion/deletion, numeric coordinate editing, undo/redo and import/export.
- Camera/viewBox no longer follows edited geometry; tests exercise pointer-transform stability.
- Outline JSON → Shape Document 0.1.0 adapter maps axes, derives station widths from sampled outline intersections, scales longitudinal guide coordinates, clears derived cache and marks section/rocker values template-derived.
- A new cross-path test now calls the existing analytic loft on adapter output and checks watertightness, positive signed volume and near-full longitudinal extent.
- Source review found the adapter was assigning the same closed outline loop as both nose and tail boundary IDs. Latest PR branch correction uses custom end-condition markers with `boundary_curve_id = null`, and records the source outline ID, distinct role (`nose`/`tail`) and `not_extracted` status. CI now asserts this semantics. Actual tip boundary curves are still not extracted.

## Integration finding and correction in PR branch

The previous adapter scaled section stations to only 75% of the outline's half-length (for a 1600 mm outline, stations ended at ±600 mm). The analytic mesh therefore covered 1200 mm while the planform nominally covered 1600 mm.

PR branch changed station endpoints to 1 mm inside each planform tip: for a 1600 mm outline, `x = ±799 mm`. The new cross-path regression passed on CI. This makes the analytic preview envelope 1598 mm, within 2 mm of the nominal outline length.

**Remaining limitation:** zero-width section tips are not supported. The 1 mm inset is a workaround; the endpoint sections retain template-derived thickness and profiles. A closed positive-volume mesh does not prove that the 3-D shape faithfully matches the planform or is hydrodynamically/manufacturing correct. The loft still interpolates station width and analytic deck/bottom samples, not the exact planform curve.

## Review findings / risks

| Priority | Finding | Evidence / consequence | Required exit evidence |
|---|---|---|---|
| P0 | PR #11 is still Draft and not in main | Green CI is on PR merge commit, not a merged release | Review, update against current main, decide merge; preserve green CI |
| P1 | Nose/tail boundary curves are not extracted | **Corrected in latest PR branch:** custom nose/tail markers no longer claim the full closed outline as a boundary ID; they carry source-curve ID, role and `not_extracted` status. Actual semantic end curves are still absent | Add actual distinct nose/tail boundary curves or keep these markers strictly non-geometric; add surface-consumer tests before patches |
| P1 | Planform mirror intent is not persisted | Editor geometrically normalizes symmetry; Shape Document 0.1.0 stores outline anchors only. Issue #12/spec exists, runtime/schema follow-up not implemented | Versioned schema 0.2 mirror record, stable centreline/pair IDs, handle swap mapping, round-trip/migration tests |
| P1 | Tip sections are not physically tapered | 1 mm inset and template-derived tip thickness; current mesh closes with a narrow but thick cap | Define tip station/thickness treatment; test positive volume, thickness limits and planform-vs-mesh envelope deviation on several outlines |
| P1 | Self-intersection checks are sampled | Browser screen uses 64 samples/segment; adapter uses 96. Narrow loops/near-tangencies can evade detection | Adaptive subdivision or robust cubic/cubic intersection tests; adversarial crossing and near-tangent fixtures |
| P1 | Mesh/outline parity is not tested | Cross-path test verifies closed volume and X envelope only; station-width sampling does not ensure the full 3-D mesh matches exact curve outline | Compare mesh planform boundary to source cubic at stations/intermediate X; report max/RMS deviation and reject unacceptable cases |
| P1 | Curve semantics are duplicated | Browser JavaScript editor and Python Bezier prototype are separate; Issue #3 has no source-of-truth/interchange decision | Versioned neutral curve contract; cross-language round-trip and operation parity fixtures before binding UI to kernel |
| P2 | No editable 3-D sections or controlled surface patches | Cross-section UI is a placeholder; current analytic loft is station/profile based; no B-rep, G0/G1 validation, STEP/STL export or kernel connection | Editable deck/bottom/rail section model; measured continuity/fold/validity gates; export round-trip |
| P2 | Browser tests are not full E2E | Node test uses DOM/SVG transform harness; no real browser automation in CI | Browser-based pointer, import/export, camera, accessibility and invalid-outline test suite |

## Test/acceptance ledger

| ID | Gate | Status |
|---|---|---|
| OI-01 | mm coordinates, stable IDs, axis mapping, continuity transfer, schema validation | **Pass in PR CI** |
| OI-02 | Width sampled from outline; station frames follow longitudinal coordinates | **Pass in PR CI** |
| OI-03 | Rocker/stringer longitudinal guides scale to nominal length | **Pass in PR CI**; vertical values remain template-derived |
| OI-04 | Adapter document → analytic loft: watertight, positive volume, near-full X envelope | **Pass in PR CI** on the 1600 × 520 fixture; mesh X range ±799 mm |
| OI-05 | Mirror constraint persistence and 0.1→0.2 migration | **Open** (Issue #12) |
| OI-06 | Exact planform/mesh parity and width interpolation error bounds | **Open** |
| OI-07 | Adaptive/exact cubic self-intersection and near-tangency | **Open** |
| OI-08 | Correct semantic nose/tail boundary curves | **Safe marker semantics pass in latest PR CI; actual boundary extraction open** |
| OI-09 | Real-browser E2E tests | **Open** |
| OI-10 | Editable sections, surface continuity, kernel/export | **Open** (Issues #3, #5, #7) |

## Prioritized next work

1. **P0 — Rebase PR #11 on current main, review its 4-commit delta, and keep it Draft until accepted.** Latest head CI is green, but branch divergence and pending review remain; do not claim integration.
2. **P1 — Keep nose/tail markers non-geometric until real tip boundary curves are extracted.** The latest PR correction is accepted by tests as safe metadata semantics; actual boundary extraction and patch-consumer tests remain open.
3. **P1 — Outline-to-mesh parity suite.** Include straight/round nose, pintail, swallow, concave/asymmetric and near-zero tip width fixtures; measure X/Y envelope and station-width interpolation error. Test the actual adapter-generated document through the loft, not only isolated station widths.
4. **P1 — Persist mirror intent (Issue #12).** Schema 0.2, stable IDs, swapped incoming/outgoing reflected handles, atomic mirrored insert/delete, migration warnings, and asymmetric-disabled fixtures.
5. **P1 — Tip treatment.** Replace the 1 mm inset workaround with an explicit tip/taper model; require thickness and volume validity at the nose/tail.
6. **P1 — Curve validation.** Adaptive or robust cubic intersection/near-tangency tests; keep sampled screening labelled as screening until validated.
7. **P2 — Surface core.** Editable deck/bottom/rail sections, patch-boundary G0 and requested G1 measurement, fold/self-intersection checks, reproducible mesh/B-rep validity.
8. **P2 — Export gate.** Only after geometry validation, define mesh chordal/angular error, STEP/STL round-trip and 1:1 template tests.
9. **Later — CAM/CNC.** Blank stock, tool/holder, toolpaths, postprocessor, machine envelope, collision and rest-material checks remain blocked by reliable validated surface geometry. CFD/hydro/scan-to-CAD validation follows later.

## Completion statement

Latest PR-head CI run #182 [success](https://github.com/Rolpse/wingshape_cad/actions/runs/46217196524) reports **83 Python tests and 17 Node tests passed**, including the cross-path loft regression and end-condition marker semantics. Main CI run #178 passed 75 tests on the documentation checkpoint. No local tests were run. No 3-D kernel, CAM output, STEP/STL output, manufacturing validation or CFD work is claimed. PR #11 remains Draft and its code is not integrated into `main`.


## Latest live checkpoint — 2026-12-01

- Main HEAD is `ab463168a601589c60454476706a27d4cbdd4861` (`Refresh outline editor integration checkpoint for Dec 1`). This commit only refreshes this checkpoint document; it is not a geometry milestone.
- Main GitHub Actions run [#185](https://github.com/Rolpse/wingshape_cad/actions/runs/46538593166) completed successfully. The `unittest` job ran **75 tests** and returned OK.
- PR #11 remains open and Draft, head `dc7f9f35f64bd25732816613f2980ac8aadda6dc`. Current compare against main: **53 ahead / 6 behind**, diverged; GitHub now reports `mergeable=false`. No submitted reviews or inline review threads are present. Latest PR-head CI [#182](https://github.com/Rolpse/wingshape_cad/actions/runs/46217196524) passed **83 Python and 17 Node tests**; these results are branch-level, not main integration.
- PR #2 remains open and non-mergeable; current compare is **25 ahead / 65 behind**. Its head CI run #79 succeeded (48 tests in the PR checkpoint), but it has not been reconciled with current main.
- PR #6 remains open and Draft/non-mergeable; current compare is **4 ahead / 63 behind**. Its head CI run #80 succeeded, but the branch is architecture documentation only, not surface-kernel implementation.
- Issue #12 mirror-constraint persistence/schema migration is still specification-only. Issue #3 Python/C++ source-of-truth boundary remains unresolved.

**Decision:** No new geometry dependency is fulfilled. Keep curve-backed section loft, controlled surface patches, export parity and CAM/CNC gates blocked. The next useful gate is PR #11 reconciliation/review plus explicit mirror-constraint persistence and robust planform/mesh parity/intersection validation; do not begin CAM or claim surface-core acceptance.
