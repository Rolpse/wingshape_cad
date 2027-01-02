# CAD development agent workflow
Read README.md, docs/engineering/CAD-V01-ROADMAP.md and the existing domain and geometry contracts before changing code.
## One task at a time
Start with canonical document-to-mesh integration. Inspect existing implementations and add regression tests before refactoring. Then implement the 2D editor, loft integration, 3D preview, and export in separate reviewable PRs.
## Verification
Run python -m unittest discover -v. Record actual test results and any environment limitations in each PR. CI must pass before review. Include manual UI checks when applicable.
## Guardrails
Work on feature branches; never push directly to main, merge automatically, or change machine limits. Do not generate machine-ready NC without separate operator validation. Preserve existing file formats and document any migration. Stop for human review if requirements conflict.
## Handoff
Each PR should list changed files, tests run, remaining work, and the next smallest task. No agent is assumed to run continuously without a separately configured execution service.
