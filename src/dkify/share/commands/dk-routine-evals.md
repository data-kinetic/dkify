---
name: dk-routine-evals
description: Routine (daily) — run due eval suites and running experiments inside the evals budget; decide each experiment by one PR.
argument-hint: "[--repo owner/name] [--dry-run]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`. The eval design is `common/routines/evals.md`.

- **Cadence**: daily. A person may run it by hand at any time; a suite runs only when its own `cadence` is due.
- **Tier**: `pr`. It writes eval rows (`[evals] results`, append-only), files `eval-check-*` findings, and opens at
  most one `routine/evals-*` PR per run. It never merges, never edits a case, never deletes an experiment.
- **Budget**: `[routines.budget] evals` USD per day. Today's `cost_usd` across every row counts against it; each run
  gets at most what is left and at most its own `budget_usd`. At the cap the rest is skipped and recorded.
- **Decisions**: only an experiment's own rows decide it (variant rows whose run id starts `exp-<experiment file
  stem>-`; the routine runs it that way, and hand-written rows must use the same prefix). `better` past its `margin`
  → `graduated`, and the suite's `baseline` becomes the variant in the same PR; `worse` → `failed`; still
  `inconclusive` once its own rows have spent its `budget_usd`, or at its `deadline` → `failed`. Each comes with its
  reason, in the experiment file, in the PR.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/evals/`; never committed.

## Steps

1. `dkify --json eval check`. If it exits 1, the routine still runs; the failing suites are filed, not run.
2. `dkify --json routine evals` (add `--dry-run` to see what it would run and decide).
3. Report the suites run (rows, errors, spend), the experiments decided, and the PR it opened, from the record's
   `sources` and `actions`. Do not compare results yourself: `dkify eval compare` is the only verdict.

## Output

```
dk-routine-evals <run_id>: <n> suite(s) run, <m> experiment(s) decided, $<spent> of $<cap>
  PR: <url or none>
  record: .dk/runs/routines/evals/<run_id>.json
```

## User input

$ARGUMENTS
