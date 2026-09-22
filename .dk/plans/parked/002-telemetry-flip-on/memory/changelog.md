# Changelog

## Session 2026-09-07T06:19:02Z

- Feature created: telemetry-flip-on — spec written from
  `docs/telemetry-rollout-coordination.md` (dkify#42 flip-on work: harness delivery,
  OTLP default flip, live acceptance, close-out). 5 user stories, 11 functional
  requirements, 6 success criteria, 2 `[NEEDS CLARIFICATION]` markers left for
  `/dk.clarify`. Requirements checklist and memory context initialized. Open external
  gates recorded in `blockers.md` (monorepo#69, dk-alchemy#1705, monorepo#65).

## Session 2026-09-07T07:06:00-05:00 — T017 implemented

- T017 [US3]: created `scripts/telemetry-live-acceptance.sh` — a thin runbook wrapper
  over `dkify telemetry verify-live`. Resolves the `dkify` entry point (this repo's
  `.dk/.venv/bin/dkify`, else a `dkify` on PATH), forwards all args verbatim, and
  `exec`s so the step's distinct exit code (0 PASS / 2 BLOCKED / 3 DEFECT) is relayed
  unchanged. Verified blocked path: no consent → `BLOCKED` + exit 2; `DK_TELEMETRY=0`
  → `BLOCKED: DK_TELEMETRY=0` + exit 2. Full suite: 1612 passed, 11 skipped.
- Note: the wrapper calls the venv console script, NOT `python -m dkify.cli` —
  `cli.py` has no `__main__` guard, so `-m` is a silent no-op (exit 0), which would
  defeat the blocked-path contract. The console script does `sys.exit(app())` and
  relays the exit code.