# MOCNC static NC validator hardening — rebuild branch

Status: implementation slice on a clean branch based on current `main`.

## Scope
- Preserve the deliberately restricted explicit G00/G01 parser.
- Restrict numeric syntax to ASCII decimal tokens; reject Unicode digit lookalikes.
- Reject unsigned-line-number violations, duplicate words, unsupported addresses and malformed comments.
- Reject floating-point overflow and non-zero underflow.
- Validate configured feed ceilings and only configured axis limits.
- Do not infer machine limits, units, spindle data, calibration or work zero.

## Safety boundary
This is static parsing and configured-value checking only. It is not an Estlcam emulator, toolpath generator, collision/rest-material checker or machine release. No machine-ready NC is produced. The operator must independently verify measured machine data, units, work zero, tooling, stock, fixtures, E-stop, simulation and controlled air-cut before any real machining.

## Validation
Regression tests use synthetic, safe parser examples explicitly marked not for machine execution. GitHub Actions must pass on this exact branch head before this change is considered CI-verified.
