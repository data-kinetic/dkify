# Interactive execution mode — run a phase in the caller's session, not a subprocess

**Date:** 2026-09-21
**Repo:** dkify
**Driver:** a full feature (96 tasks) driven through `dkify auto` + `dkify swarm` from an
interactive Claude Code session, measured end to end.

## 1. The measurement

| phase | transport | cost |
|---|---|---|
| `/dk-stage` | in-session skill, no subprocess | **seconds** |
| `dk-tasks` | `claude -p` | ~17 min, ×3 attempts |
| `dk-analyze` | `claude -p` | hung 1h42m at 5.92s CPU, zero output |
| swarm, pre-fix | `claude -p` per task | 7.75 min/task |

`/dk-stage` is the control. It did comparable work — parse 96 tasks, group into 6 stages,
write a 240-line checkpoint — and cost seconds, because the body executed in a session that
already held the spec, the plan and the task list.

Every other phase spawned a process that re-read ~100KB of artifacts the caller already had,
could not share the caller's prompt cache, and had no lifecycle the caller could observe.
Two of this run's worst findings — I-016 (a phase hung for 1h42m with no timeout) and I-017
(waves planned in parallel, executed serially) — are dkify reimplementing, badly, machinery
the host harness already provides.

## 2. What this is NOT

Not a replacement for the headless path. That stays exactly as it is, because it carries
three things interactive cannot:

- **ARC / k8s.** Carbon's certified baseline promotes `images: {api, runner}`; a native
  subagent cannot exist in a `carbon-arc` pod.
- **Non-Claude agents.** goose, codex, gemini, qwen have no equivalent surface.
- **Durability.** A subagent dies with its session. `dkify auto resume` crossing a session
  boundary is only possible because state lives in sqlite and markdown.

Interactive is a **third transport behind the same contract** — which is what carbon already
proves is possible, since local-CLI and ARC-pod are two transports behind that same contract
today.

## 3. The seam, and the trap in it

`implement_task()` already takes `invoke: Callable | None`. The naive move is to pass a
null invoker: let the agent do the work, then run the existing machinery over the dirty tree.

**That silently breaks rollback.** `implement.py:319-322` captures `pre_untracked` and
`pre_tracked` *before* the agent runs and treats them as pre-existing — protected from the
scoped rollback, by design, because after the fact nothing distinguishes a file the task
wrote from one that sat untracked for a year (the guard that exists because an unrelated
failing task once deleted an 8.6GB corpus).

Work the agent did *before* calling dkify is indistinguishable from that. A failed gate
would report red and leave the work in the tree — the exact half-state the envelope exists
to prevent.

So interactive mode is **two-phase**, and the split is the whole design:

```
dkify implement begin  --task T012      # snapshot pre-state, open the ledger run
   ... the calling agent does the work, in-session, uncommitted ...
dkify implement verify --run <run_id>   # gates → commit-on-green | scoped-rollback-on-red
```

`begin` captures exactly what `implement_task` captures at the same instant — `pre_sha`,
`pre_untracked`, `pre_tracked` — and persists it. `verify` restores that context and runs
the unchanged remainder: gates, rollback limits, commit with the run id in the trailer,
tasks.md tick, ledger finalisation. **No guarantee is reimplemented and none is relaxed.**

## 4. Scope

1. `execution.mode: interactive | headless` in `.dk/config.yaml`, default `headless`.
   Reader in `config.py` beside the existing block helpers.
2. `dkify config get <dotted.key>` — so a skill body can branch without parsing YAML by hand.
3. `dkify implement begin` / `dkify implement verify`, persisting the snapshot under
   `.dk/runs/<run_id>/interactive.json`.
4. Command bodies (`templates/commands/dk-implement.md`, `dk-swarm.md`) gain an
   **Interactive mode** section that branches on the config key. Headless text unchanged.
5. `dkify doctor` reports the active mode, so it is visible rather than inferred.

Out of scope for this increment: `dk-auto` phase-level interactive dispatch (the authoring
phases — specify/clarify/plan/tasks — are already pure skill bodies and need no CLI at all
once the orchestrator stops shelling out). Land the task-level seam first, prove it, then
lift it.

## 5. Verification

- Unit: `begin` then `verify` on a task whose work passes gates → committed, ticked, ledger
  `done`, exactly matching what `implement_task` produces headlessly.
- Unit: same, gates fail → **work rolled back**, ledger `failed`, tree clean. This is the
  test that would have caught the naive null-invoker design.
- Unit: pre-existing untracked junk present at `begin` survives a rollback at `verify`
  (the 8.6GB-corpus guard, still intact).
- `execution.mode` absent → every existing path behaves identically (default headless).
- End to end in `stryker-apac`: drive remaining Stage 1 tasks interactively and compare
  wall-clock per task against the 7.75 min/task headless baseline.
