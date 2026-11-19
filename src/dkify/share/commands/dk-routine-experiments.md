---
name: dk-routine-experiments
description: Routine (daily) — propose bounded eval experiments from named evidence by one PR, inside the experiments budget.
argument-hint: "[--repo owner/name] [--dry-run]"
---

## Routine

This is a **routine**: a scheduled dkify skill with one job and one record (`common/routines/README.md` in the dk
hub), run through `dkify routine`. The design is `common/routines/evals.md § Experiments`.

- **Cadence**: daily, after `dk-routine-evals`.
- **Tier**: `pr`. It opens at most one `routine/experiments-*` PR per run that adds `state = "proposed"` experiment
  files under `.dk/evals/experiments/`. A person moves an experiment to `running`; `dk-routine-evals` decides it.
- **Budget**: `[routines.budget] experiments` USD per day bounds the sum of the `budget_usd` of everything proposed
  that day: experiments already on the branch with `proposed = <today>` count first, then this run's proposals.
- **Refused**: no named evidence (an issue or PR number, a URL, a sha, a run or finding id); a failing experiment
  check or an unknown suite; a duplicate of a proposed or running experiment; a repeat of a failed or shelved one
  (same subject and variant) without a `change` that says what is different; anything past the cap.
- **Record**: `dk.routine-run.v1` under `.dk/runs/routines/experiments/`; never committed.

## Steps

1. Read the evidence: `dkify --json routine show triage`, `dkify --json routine show ci`, the last day's reverts on
   the default branch, and `dkify --json eval history` (every experiment ever tried, with its outcome and reason).
2. For each gap worth testing, write one proposal to `.dk/runs/evals/proposals.json` (a JSON list): `hypothesis`,
   `evidence` (named), `subject` `{kind, name}`, `variant`, `suite`, `metric`, `margin`, `budget_usd`, `deadline`
   (YYYY-MM-DD), and `change` when it revisits a failed experiment. Search history first: a repeat needs a change.
3. `dkify --json routine experiments` (add `--dry-run` first to see what it would refuse).
4. Report the PR and each refusal with its reason.

## Output

```
dk-routine-experiments <run_id>: <n> proposed, <m> refused
  PR: <url or none>
  refused: <hypothesis>: <reason>
  record: .dk/runs/routines/experiments/<run_id>.json
```

## User input

$ARGUMENTS
