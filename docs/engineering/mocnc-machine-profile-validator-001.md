# MOCNC machine profile and static NC validation 001

Status: draft implementation on `automation/cam-machine-profile-validator`; not machine-approved.

## Target identity

- Machine: custom MOCNC
- Kinematics: 3 linear axes, XYZ
- Controller board: Arduino UNO
- Firmware/CAM mode: Estlcam
- Estlcam version: **not configured**
- Profile schema: `1.0.0`

Only the target identity above is currently known. No travel, calibration, feed, spindle, work-zero or postprocessor values are inferred.

## Explicitly unconfigured values

The reference profile stores JSON `null` for:
- Linear and feed units
- Minimum and maximum travel for X, Y and Z
- Maximum feed
- Estlcam version
- Maximum spindle RPM

Spindle output remains disabled/unverified. Calibration and work-zero procedure verification remain false. Operator release is mandatory.

A null value means unknown, not zero, unlimited, default, or a value to be guessed.

## Static validator contract

The existing restricted validator remains limited to one explicit G00 or G01 per motion line. It rejects modal-only moves, arcs, unsupported addresses, duplicate words, malformed comments, invalid feed values and coordinates outside configured limits.

Profile integration:
- Only explicitly configured limits are passed to the validator.
- An absent unit or incomplete XYZ envelope produces a warning; it is not silently treated as safe.
- A configured maximum feed is enforced.
- Axis limits must be finite and strictly ordered.
- Linear and feed units must agree (mm with mm/min; inch with inch/min).
- Unknown spindle capability does not enable spindle words.
- The profile cannot certify Estlcam dialect compatibility, tool/fixture clearance or physical machine travel.

## Acceptance matrix

| ID | Case | Expected result |
|---|---|---|
| MP-01 | Reference MOCNC profile | Loads; all unknowns remain null |
| MP-02 | 3-axis XYZ identity | Accepted; rotary axes rejected |
| MP-03 | Complete finite ordered travel limits | Accepted |
| MP-04 | Partial, reversed or non-finite travel limits | Rejected |
| MP-05 | Unknown or mismatched units | Rejected |
| MP-06 | Positive configured feed ceiling | Accepted and enforced by validator |
| MP-07 | Feed above configured ceiling | NC validation error |
| MP-08 | Unconfigured spindle with RPM/output claim | Rejected |
| MP-09 | Operator release disabled | Rejected |
| MP-10 | Unknown profile keys/schema version | Rejected |
| MP-11 | Incomplete profile validation | Warnings disclose missing units/envelope |
| MP-12 | Static valid G00/G01 sample | Parser acceptance only; never machine release |

## Safety boundary

This work does not generate toolpaths or machine-approved NC. It does not model stock, tools, fixtures, clamps, machine kinematics beyond XYZ identity, backlash, steps/mm, squareness, homing, soft limits, spindle wiring, emergency stop or Estlcam postprocessor behavior.

Before any machine use, the operator must measure and enter travel limits, confirm units and feed semantics, verify controller/Estlcam versions and output dialect, verify calibration and work-zero procedure, configure tool/stock/fixture data, simulate in the target CAM/controller workflow and perform a controlled spindle-off air cut. Operator approval remains a separate release gate.

## Next implementation priorities

1. Confirm this branch's GitHub Actions run and address any failing tests.
2. Add profile schema JSON Schema plus compatibility/version migration policy.
3. Tighten NC lexical/parser behavior with explicit safe fixtures (comments, line numbers, signed decimals, duplicate words, unknown words, malformed numeric forms).
4. Add machine-profile-driven unit and per-axis limit tests without inventing measured values.
5. Only after measured machine and stock/tool data exist, specify stock/fixture/tool models and collision/rest-material requirements. No toolpath output before geometry and machine configuration gates pass.


## Versioned JSON Schema gate

The machine-profile 1.0.0 shape is now also published as
`schemas/cam/machine-profile-1.0.0.schema.json` using JSON Schema Draft 2020-12.
The schema rejects unknown properties, unsupported controller/kinematics declarations,
partial per-axis limit pairs, and non-positive configured feed/RPM values. The Python
loader remains the semantic authority for cross-field constraints that JSON Schema
does not conveniently express here (for example, minimum < maximum and matching
linear/feed units). Tests validate the reference profile against the published schema
and exercise rejection of unknown fields and partial axis limits.

This schema validates configuration structure only. It does not establish that any
machine value is measured, correct, calibrated, or safe.


## NC lexical hardening follow-up

The static parser accepts ASCII decimal digits only. Unicode digit lookalikes are rejected rather than being passed to Python numeric conversion. Optional N line numbers must be unsigned ASCII integer tokens; signed and decimal forms are rejected. Numeric overflow in coordinate and feed tokens is rejected by the existing finite-value checks.

These checks are parser-syntax safeguards only. They do not prove compatibility with every Estlcam version or controller dialect.


## Numeric underflow hardening (2026-12-09)

The NC numeric conversion path now rejects non-zero decimal tokens that underflow to IEEE-754 `0.0`, in addition to rejecting infinities/overflow. This avoids silently changing a tiny non-zero coordinate or feed into an exact zero during parsing. Regression tests cover both coordinate and feed underflow using deterministic decimal fixtures. This remains syntax/numeric validation only; it is not a machine-safety claim.
