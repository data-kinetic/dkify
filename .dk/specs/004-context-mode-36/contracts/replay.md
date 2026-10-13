# Contract: the forced-compaction replay harness and its matrix (`dk.context-mode-replay.v1`)

> Repo-only tooling, `scripts/context_mode/replay.py` (AD-13). Source design: 017
> `contracts/replay-report.md`, re-shaped for 3.6 (AD-14). **dk-os 012 owns selection, statistics,
> the decision rule and the report**; the harness runs and writes a matrix.

## CLI

```bash
uv run --project <dkify checkout> python <dkify checkout>/scripts/context_mode replay \
    --tasks <dk-os pilot/replay-tasks.json> --repo <dk-os checkout> --root <replay root> --out <dir> \
    [--max-runs 20] [--wall-s 3600] [--expect-workspace <uuid> --expect-api-base <url>] [--json]
```

## Preconditions (refusals before the first agent, exit 2)

1. `dkify.budget` importable (dkify#607, X-D); else "the gate CPU budget is not on this dkify line".
2. `--tasks` is `dk.pilot.replay-tasks.v1`.
3. Connected (`<repo>/.dk/runs/ops/` exists or `[ops] enabled`): `dkify --json ops status` must
   report `workspace_id == --expect-workspace` and `api_base == --expect-api-base`, else refused
   (until dkify-ops reports both fields, a connected replay cannot start). Unconnected: runs
   local-only.
4. An `on` arm needs a ready runtime (`check`) and no `permissions.ask` in the worktree's
   `.claude/settings.json` / `settings.local.json` (P-7: refused, naming the file and rules).

## Per case (one agent process at a time)

- Arm order: even case index → `off, on`; odd → `on, off`; recorded per row (AD-15).
- Before each run: wait while the 1-minute load > `budget.size(cfg)`, saying so once per wait;
  record `load_at_start`.
- Preparation, identical in both arms: `git worktree add <root>/<case>-<arm> <base_sha>` (one at a
  time); no `.dk/config.toml` at `base_sha` → `unrunnable: not-a-3.6-project`; `dkify sync` there;
  `[execution] worktree_setup` through `swarm.run_setup`; the lane model from the task row's lane
  via `lanes.<lane>.claude` at `base_sha` (A-11).
- The unit: `claude -p "/dk-implement <spec> <task>" --output-format json --setting-sources
  project,local --mcp-config <run>/mcp.json --strict-mcp-config --settings <run>/settings.json
  [--disallowedTools mcp__plugin_context-mode_context-mode__ctx_upgrade] --model <lane model>
  --session-id <uuid> --dangerously-skip-permissions < /dev/null`, env
  `CLAUDE_CODE_AUTO_COMPACT_WINDOW=100000`, `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE=38`,
  `CLAUDE_CODE_DISABLE_AUTO_MEMORY=1`, plus the opt-in's Claude environment. Run through
  `swarm._shell` (own process group, `killpg` on `--wall-s`).
- `off` arm: empty `mcp.json`, settings = the compaction recorder only. `on` arm: the opt-in's
  `mcp.json` and `settings.json` (same generator, `contracts/context-mode-session.md`) plus the
  recorder. Nothing else differs.
- Recorder (port of 3.0's `HOOK_SCRIPT`): `PreCompact`, `PostCompact`, `SessionStart(compact)`;
  stdlib only; exits 0 whatever stdin holds; one `os.write` on an `O_APPEND` fd; keeps
  `hook_event_name`, `trigger`, `source`, `session_id`, `transcript_path`, its own UTC `at`.
- After the run: capture the worktree's attempts (`run_usage` capture logic over the run's
  session), append their `dk.run.v3` lines to `<out>/records.ndjson`; mirror the run directory
  (redacted, capped) to `<out>/runs/<case>-<arm>/`; `git worktree remove --force`, `git worktree
  prune`; remove the per-run state; prove the process group is gone. Next case only when the
  leftover check is empty.
- An `off` arm not ending `done` → the case is `unrunnable` with that outcome; no substitute.
- `--max-runs` (default 2 × tasks, no retries): stop at it.

## `matrix.json`

```json
{"schema": "dk.context-mode-replay.v1", "claude_version": "2.1.291", "stop_reason": "cases-reached",
 "compact_window": 100000, "compact_pct": 38,
 "rows": [{"case_id": "010-x/T012", "arm": "off", "order": 0, "outcome": "done", "gates_passed": true,
           "tokens": {"prompt": 1, "completion": 2, "thinking": null, "cache_read": 3, "cache_write": 4},
           "input_total": 8, "envelope_input_total": 9, "peak_context": 4500, "compactions": 1,
           "bailed_attempts": 1, "rereads_after": [2], "wall_s": 412.0, "list_cost_usd": 1.11,
           "extensions": [], "load_at_start": 3.2}],
 "unrunnable": [{"case_id": "…", "reason": "gate_failed"}],
 "removed": {"worktrees": 2, "state_dirs": 2, "process_groups": 2}, "leftovers": [],
 "note": "These metrics are reported independently. No overall score is calculated."}
```

Key set pinned by a test; no path in any value (the canary test covers it). `stop_reason` ∈
`cases-reached`, `max-runs`, `interrupted`, `leftover`.

**Producer version** (dkify-ops T067): `dk.run.v3` carries no dkify version, so `dkify ops run-sync` stamps the version of the dkify it dispatches with. When the records come from a dkify that is not the installed one (this branch's checkout or a worktree venv), pass `--producer-version <semver>` to `run-sync`, set to the version of the dkify that ran `run_usage export`: `uv run --project <dkify checkout> python -c 'import dkify; print(dkify.__version__)'` (pyproject's version; `3.7.2` on this branch since its port to 3.7.2).

## What the report says it does not say

N = 10 on one repository; nondeterminism; the transcript measure excludes compaction calls (the
envelope difference is per row); `rereads_after` is a lower bound that under-counts the `on` arm;
the lead's orchestration tokens outside task windows are not measured.
