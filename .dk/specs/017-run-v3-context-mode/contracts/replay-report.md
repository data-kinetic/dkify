# Contract: the Context Mode replay harness and its evidence

> **Design input for the 3.6 feature — not built here.** Since 2026-10-06 (brief "Retarget",
> D044) US-5 has moved to the 3.6 feature. 3.6 has no `compare_results`, so this file's decision
> rule (go / no-go / extend) carries over as text.

> Repo-only tooling (`scripts/context-mode-replay.py`), not shipped in the wheel.

## CLI

```
.dk/.venv/bin/python scripts/context-mode-replay.py \
  --ledger <dkify.sqlite> [--ledger <dkify.sqlite> …] \
  --repo <dk-os checkout> \
  --cases 10 \
  --out .dk/specs/017-run-v3-context-mode/verification/ \
  [--compact-window 100000] [--compact-pct 38]
```

No path is baked in. Must run from the editable venv: the harness asserts
`pin.evaluate(worktree).kind in ("ok", "warn")` before the first case and never edits the
dk-os pin. It sets `DK_TELEMETRY=0` and asserts `load_binding(worktree) is None` per worktree.

## Candidate selection

Runs with `command == "dk-implement"`, `agent == "claude"`, `outcome == "done"`, `commit_sha`
set, newest first, across every `--ledger`. Each case: `git worktree add <tmp> <commit_sha>^`;
the record's `feature`, `task_id`, `model_alias`. A base commit that cannot be checked out
(`git worktree add` fails) makes the case `unrunnable` with reason `checkout-failed`, never
`error`; the next candidate is drawn.

## Per case

1. Arm `off` (config `claude.context_mode: false`): `implement_task(…, commit_on_green=False,
   tick=False, no_review=True, budget_usd=usd_per_run)` with the default invoke.
2. Review: `review_task(…, invoke=functools.partial(run_headless, context_mode=False))`.
3. If the baseline outcome is not `pass` → case `unrunnable` (reason = baseline outcome); next
   candidate.
4. Fresh worktree, arm `context-mode` (config `claude.context_mode: true`), same steps.

SPEND: Σ of every invocation's `cost_actual_usd` (null → `usd_per_run`), checked before each
invocation; halt at Σ ≥ `usd_per_feature`.

Stop reasons: `cases-reached`, `candidates-exhausted`, `spend-cap`.

SC-002, per arm: every completed compaction's `tokens_before` equals the transcript's
pre-compaction count, and at least one compaction was captured. Either failing sets
`sc002[arm] = {"ok": false, "reason": …}`; the harness reports it and does not stop.

## `matrix.json`

```json
{"schema": "dk.context-mode-replay.v1",
 "claude_version": "2.1.289", "stop_reason": "cases-reached",
 "compact_window": 100000, "compact_pct": 38,
 "spend_usd": 0.0,
 "rows": [{"model_alias": "off", "case_id": "<feature>/<task_id>", "outcome": "pass",
           "cost_usd": 1.11, "latency_s": 412.0, "retries": 0,
           "peak_context": 44900, "compactions": 2, "bailed_attempts": 1,
           "rereads_after": [3, 1], "wall_s": 412.0}],
 "unrunnable": [{"case_id": "…", "reason": "partial"}],
 "sc002": {"off": {"ok": true}, "context-mode": {"ok": true}}}
```

`compare_results` receives only `{model_alias, case_id, outcome, cost_usd, latency_s, retries}`
of exercised cases. No `transcript_path`, `worktree_path`, run dir or any other path.

## `comparison.json`

The verbatim `compare_results(rows, "off", "context-mode", min_cases=10)` output
(`dk.routing-comparison.v1`).

## `report.md`

- Exercised and unrunnable counts, the stop reason, and the SC-002 result per arm.
- One table, one column per arm: passes / exercised, Σ cost, median cost, median peak per-call
  context, compactions per run, bailed attempts, median `rereads_after` per compaction, wall time.
- Verbatim: "These metrics are reported independently. No overall score is calculated."
- Verdict: **go** iff `eligible`; **no-go** iff `newly_failing` non-empty; else **extend**, naming
  each failed condition (`cases < 10`, `cost not strictly lower`, `latency > 1.1×`,
  `more retries`, `unknown metrics`).
- "What this pilot does not say" and "What would make this verdict wrong" (at least:
  nondeterminism at N=10, the one-repo sample). "What this pilot does not say" also states that
  `rereads_after` is a lower bound: it counts what DKOSPLAT-87's reader calls a file read. A
  `ctx_*` read that names no file, or an unclassified shell command, is not counted, so the
  Context Mode arm can be under-counted more than `off`. The verdict never gates on it.
