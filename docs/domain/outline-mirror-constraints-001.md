# Board Outline Mirror Constraints 001

**Status:** domain follow-up required by interactive outline-editor prototype PR #11
**Date:** 2026-11-29
**Applies to:** board planform outline curves in Shape Document
**Does not imply:** symmetric transverse sections, rocker, stringer, rails, foil geometry, or the complete 3-D hull

## 1. Canonical reflection

In the canonical board coordinate system, longitudinal is X (positive aft) and transverse is Y (positive starboard). The planform symmetry plane is the centreline **Y=0**. Reflection is:

\[
M(X,Y)=(X,-Y)
\]

An outline may be symmetric or free/asymmetric. Symmetry is explicit design intent, not an assumption inferred from product kind.

## 2. Persistent constraint representation (proposed schema 0.2)

Schema 0.1.0 has no persistent mirror-pair constraint. A 0.2.0 curve extension should carry an optional outline-symmetry record:

- enabled flag and plane/frame reference;
- centreline anchor IDs (nose/tail or other deliberate centreline vertices);
- explicit stable anchor-pair IDs (do not derive persistent identity from array indices);
- pair revision/constraint revision;
- import/migration report when symmetry is inferred or normalized.

Anchor and handle coordinates remain the source geometry. The constraint record preserves parametric intent and lets future edits maintain it.

For a paired anchor A and B, position is reflected: B.position = M(A.position). Because the closed outline loop is traversed in opposite direction on mirrored sides, handle mapping is swapped as well as reflected:

- B.incoming = M(A.outgoing)
- B.outgoing = M(A.incoming)

Continuity mode is compatible across the pair. Stable IDs are not regenerated when anchors are reordered.

At centreline anchors, Y=0. Incoming and outgoing handle endpoints are mirror-related about Y=0; their longitudinal X coordinates remain independently editable subject to the selected continuity mode. Do not force a centreline anchor to be Corner or Smooth solely because it lies on the centreline.

## 3. Editing semantics

- Move either anchor or handle on a paired side: update the explicit counterpart in the same transaction.
- Insert on a segment: exact De Casteljau insertion; create/assign a counterpart pair and preserve the mirror constraint.
- Delete a paired anchor: remove both in one undoable transaction, unless the deletion is a centreline anchor and the operation is explicitly supported.
- Failed deletion tolerance or failed validation: no partial geometry or constraint mutation.
- Undo/redo: restore geometry and pair metadata atomically.
- Imported outline with symmetry disabled: retain asymmetric shape; do not silently force mirror.
- Imported outline with symmetry enabled but residual beyond the stated migration tolerance: reject or explicitly normalize with a report, never silently overwrite.

## 4. Constraint tolerances

- Runtime mirror residual: max position/handle residual **≤ 1e-9 mm** after constraint application.
- Schema migration/inference tolerance: **≤ 0.01 mm** maximum residual for the sampled anchor/handle mirror test. Inference is advisory; it must not enable a constraint unless anchor pairing is unambiguous and the full handle mapping passes.
- Constraint application is deterministic sign-reflection and ID-based; array order is not identity.
- Imported constraints are validated before any dependent width/loft recomputation.

These are proposed numerical acceptance tolerances, not manufacturing tolerances.

## 5. Scope separation

Planform mirror constraints apply only to the outline XY curve. They do **not** constrain:

- deck/bottom transverse section curves or section profile asymmetry;
- rocker/stringer vertical values;
- rails and local patches beyond the outline boundary;
- foil wings, stabilizers, mast, fuselage or attachments;
- volume, mass, centroid or hydrodynamic properties.

A later 3-D symmetry feature may be separately defined if desired; it is not implied by this record.

## 6. Acceptance tests (DM-016)

1. Reflection of positions/handles produces residual ≤ 1e-9 mm for a constrained fixture.
2. Handle mapping swaps incoming/outgoing on the mirrored loop and preserves curve orientation/closure.
3. Centreline anchors remain Y=0 while allowed longitudinal handle coordinates change.
4. Insert on either side creates one explicit stable pair; curve geometry is preserved within 1e-9 mm numerical tolerance.
5. Delete pair is atomic; if bounded-error gate fails, IDs, anchors, handles and pair relation are unchanged.
6. Reorder anchors does not change mirror-pair IDs or relations.
7. Save/load round-trip preserves enabled constraint, centreline IDs, pair IDs and revisions.
8. Migration 0.1→0.2 infers symmetry only if pairing is unique and maximum residual ≤ 0.01 mm; otherwise constraint stays disabled and report records the reason.
9. Asymmetric outline with symmetry disabled is accepted and unchanged.
10. Applying planform symmetry changes no section-profile, rocker/stringer Z, foil, or unrelated feature data.
11. Invalid pair references, duplicate pair membership, self-pairing away from centreline, inconsistent continuity or non-finite handles fail closed.

## 7. Implementation boundary

PR #11 currently normalizes the editor's imported planform geometrically, but its standalone export and Shape Document adapter do not persist an explicit mirror-constraint relation. This addendum is a schema follow-up, not a claim that the relation is implemented. Keep Shape Document 0.1.0 immutable; track the optional constraint in a versioned schema update and adapter migration.
