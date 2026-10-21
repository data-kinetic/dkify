# Research

## R1 — Existing seams

`hooks.branch_plan_reason` searches changed/untracked plans and bugs using two git calls. `taskrun.PIPELINE_PATHS` protects standalone plans from accidental task ownership. The shared intent template directs root intent.md; `/dk-plan` already writes a feature-local plan. Extend these seams without a new CLI/parser.

## R2 — Migration

Baseline e8fa348e contains 16 tracked standalone notes and no intents directory. No live tracked references point at those exact 16 filenames. Preserve historical spec/research/changelog descriptions and external dk-os plan paths. Update live onboarding guidance. Add metadata and retain original body bytes.

## R3 — Readiness evidence

Audit `.dk/runs/public-readiness-audit-20261021.json` records 2026-10-21 baseline e8fa348e79eab9cd6c6adf31071e58a026b08289. Copy material findings and limitations into the tracked intent so execution does not depend on ignored/temporary files. Recheck facts before implementation and cutover.
