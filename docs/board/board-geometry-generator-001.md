# Parametric board geometry generator 001

Initial code builds a closed triangle mesh from longitudinal stations. Parameters include X, width, thickness, bottom height, deck crown and bottom concave. Cross-sections are interpolated and triangulated, with nose/tail caps. OBJ and binary STL export are supported.

## Limitations
Not an interactive CAD GUI or B-rep kernel. No STEP export, control-point editor, scan import, curvature analysis or manufacturing qualification. Rail cross-sections are approximate. Volume is mesh-derived and needs independent validation.

## Demo
Starter JSON: examples/board/wingfoil-1600x520-starter.json
Run: python -m src.board.generate_demo build/board-demo examples/board/wingfoil-1600x520-starter.json

Outputs OBJ and STL. Generator checks mesh closure and positive volume; tests cover envelope, watertightness, exports and sampling stability.


## Longitudinal rocker integration (prototype)

A board definition may optionally carry a `rocker_profile`. Its knots use
`x_mm`, `z_mm` and dimensionless `dz_dx`; the profile domain must cover
the complete station X interval. The profile value is an additive vertical
offset in millimetres applied to the interpolated station `bottom_z_mm`.
With no profile, legacy geometry is unchanged. The same offset is applied to
the nose/tail cap centres. This is a centreline offset shared by the section;
it is not yet a spatially varying longitudinal surface curvature across Y.

JSON accepts an optional `rocker_profile` array with the same knot fields.
The current mesh test measures the offset against a no-profile mesh at matching
ring X coordinates. This is still a triangulated loft prototype, not a NURBS
surface or a machine-qualified model.


## Adaptive longitudinal mesh sampling

A board definition may set `rocker_max_deviation_mm` together with
`rocker_profile`. The generator unions adaptive profile X samples with the
regular station samples before evaluating transverse station parameters.
This increases longitudinal mesh density in curved rocker regions without
changing transverse perimeter sampling.

For each candidate interval contained in one Hermite segment, the sampler
forms the cubic difference between the profile and its endpoint chord, then
evaluates its extrema at the real roots of the quadratic derivative and at the
interval endpoints. The tolerance therefore bounds the vertical rocker
centreline chord deviation per accepted interval, up to floating-point
rounding. It is not a Hausdorff bound for the complete 3D surface and does not
control transverse-profile or rail interpolation error.
The setting is optional; when omitted, the previous fixed sampling schedule is
preserved. Adaptive rocker sampling requires a finite positive tolerance and a
profile covering the complete board X domain.


The section refinement estimator probes each candidate interval at 15 evenly
spaced interior positions (1/16 through 15/16 of its length). This reduces the
chance that a narrow between-probe deviation is missed compared with the former
three-probe check. Accepted intervals satisfy the configured tolerance at those
15 lateral-grid probe locations; this remains a sampled criterion, not a
continuous or Hausdorff error certificate.


## Rocker curvature continuity diagnostic

The piecewise cubic-Hermite rocker is C1 at shared knots because each knot
stores one common value and one common dz/dx tangent. It is not necessarily
C2: adjacent segments can have different one-sided second derivatives.
LongitudinalProfile.second_derivative_sides(x_mm) reports the exact left and
right limits at an interior stored knot, in 1/mm. Their difference quantifies
the second-derivative jump for review; the diagnostic does not alter the
profile or claim a G2-continuous surface.


## Profile-wide rocker second-derivative jump report

`LongitudinalProfile.second_derivative_jumps()` reports every interior Hermite knot in
increasing X order. Each record contains `x_mm`, the exact left and right
limits of `d²z/dx²`, and their absolute difference, all derivative quantities
in 1/mm. A two-point profile returns an empty tuple. This is a diagnostic
summary only: it does not smooth the rocker or impose C2/G2 continuity.


## Optional C2-continuous rocker interpolation

`LongitudinalProfile.with_c2_continuity()` returns a new profile with the
same knot X/Z values and unchanged nose/tail tangents. It solves the tridiagonal
system obtained by equating the exact left/right second derivatives at every
interior Hermite knot. This is a clamped cubic-spline construction and gives
C2 continuity of the graph `z(x)` at stored knots, subject to floating-point
rounding. Interior tangents are adjusted; monotonicity and freedom from
overshoot are not guaranteed. The original profile remains unchanged, and
callers opt into the new profile explicitly.



## Longitudinal interval numeric limits

The rocker profile rejects adjacent X coordinates whose subtraction overflows
or whose reciprocal-square is not representable as a finite floating-point
value. The latter is required by the analytic second-derivative calculation
and the clamped C2 tangent solve. This rejects numerically degenerate intervals
rather than allowing non-finite derivatives to propagate into mesh sampling.


## Sampling argument validation

Both the station-based board generator and analytic section loft require integer sampling counts. Boolean values are rejected explicitly even though Python treats True as an integer subclass. Fractional counts are rejected at construction or entry validation rather than leaking a TypeError from range() inside mesh generation. This keeps invalid sampling configuration failures deterministic and local to the public API boundary.


## JSON sampling count validation

The JSON loader validates `perimeter_samples` and
`longitudinal_samples_per_interval` as integer values before constructing a
`BoardDefinition`. It does not coerce fractional values or JSON booleans with
`int()`: Python treats booleans as integers, and coercion would otherwise
silently turn `12.5` into `12` or `true` into `1`. Invalid values fail
with a field-specific `ValueError` at the input boundary.


## Longitudinal sample-count validation

`LongitudinalProfile.sample(count)` requires a genuine integer count of at
least two. Fractional values, integral floats, booleans and non-integer values
are rejected at the public API boundary instead of failing later inside
`range()`. The returned sample sequence includes both profile endpoints.


## Exact single-interval rocker chord diagnostic

`src.board.rocker_diagnostics.rocker_chord_deviation_mm(profile, x0_mm, x1_mm)`
returns the maximum vertical distance between a Hermite rocker segment and
the straight chord joining the requested endpoints. The maximum is computed
from the real roots of the derivative quadratic, not from fixed probes. The
interval must remain within one stored Hermite segment; callers should split
at profile knots. The result is in millimetres and is suitable for independent
checks of an emitted mesh ring interval. It is a one-dimensional centreline
metric, not a 3D surface or Hausdorff error certificate.


## Exact rocker-to-mesh chord diagnostic, including tip caps

`mesh_rocker_chord_deviation_mm(profile, mesh, perimeter_samples)` measures
the maximum vertical deviation between the analytic rocker and the straight
rocker chord over every consecutive mesh-ring interval **and both tip-cap
intervals**. The first and last nonzero-width mesh rings are inset from the
zero-width nose/tail tips; the final two mesh vertices store the cap centres.
Their X coordinates are included in the longitudinal interval sequence, so
curvature between a tip and its first/last ring is no longer omitted.

Each interval is split at stored Hermite knots before evaluating exact cubic
extrema. The function validates finite, ordered cap-centre and ring X
coordinates and requires both cap centres to bound the ring sequence.

The result is in millimetres and measures only the rocker centreline
contribution. It does not certify the full 3D surface, transverse section
interpolation, rail geometry, or a Hausdorff error. The adaptive-sampling
regression test compares this measured value against the configured
`rocker_max_deviation_mm` on the generated mesh, rather than only asserting
that adaptive sampling created additional vertices.

## Exact zero-area triangle diagnostic

`BoardMesh.degenerate_face_indices` returns the face indices whose
triangle cross product is exactly zero in floating-point arithmetic. This
detects repeated-vertex and collinear triangles without relying on a visual
inspection. An empty tuple means no exact zero-area faces were found.

This is deliberately not a near-degeneracy threshold: small but nonzero
triangles are not classified as degenerate, and the diagnostic does not certify
aspect ratio, minimum feature size, self-intersection, or numerical conditioning.
