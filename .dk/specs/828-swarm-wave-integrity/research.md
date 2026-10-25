# Research: Swarm wave integrity

All line references are origin/main f87126ed (dkify 3.10.1), measured 2026-10-25.

## R0 — The incidents reproduce on main

`research/repro_787.py` (helpers from `tests/acceptance/test_swarm.py`) and `research/repro_783.py` (helpers from `tests/unit/test_nudge.py` and `obs_fixtures.py`) were copied into the test tree, run, and removed. Logs: `research/repro-787.log`, `research/repro-783.log`.

| Test | Main | Expected |
|---|---|---|
| lead `Edit a.py` mid-wave (T001 declares `a.py`) | exit 0, silent | exit 2 naming T001 |
| lead `git commit -am …` mid-wave | exit 0, no output | exit 0, run id in the output |
| `swarm amend --run R --task T001 --add-file tests/test_a.py`, lead defers T004, merge | `invalid choice: 'amend'` | T001 ticked and declaring the file, deferral kept, clean tree |
| state record: lane edits its own row by hand, lead defers T004, merge | PASSES: merge succeeds, deferral kept, the lane's declaration dropped with "beyond ticks are not merged" | lane row adopted |
| live wave (T002 lane done before 3 nudges, T003 lane working) | `('handoff', '3 nudges or no-change holds in a row without progress (max_consecutive=3)', 'stalled')` | hold, no handoff |
| packet during that wave | T002 and T003 `runnable`, `attempts: 0` | neither runnable |

What main already has (so this feature does not redo it): the wave base and lead branch are in `swarm.json` (`swarm.py:491-495`); a `tasks.md` conflict no longer fails a lane (the target's copy wins and the tick is re-applied, `swarm.py:617-648`); `task rebegin` exists (#881); `nudge.read_runs` already merges lane logs of prepared runs (`nudge.py:146-160`, #695) — but `build_packet`'s runnable list and counts come from `report.task_states` (`report.py:179-201` → `state.view`, which reads only the lead's `tasks.jsonl`, `runlog.py:126-135`), and `rails` (`nudge.py:280-314`) never looks at a wave.

## R1 — Where the lead guard can live, and what it may cost

- The PreToolUse matcher already sends `Edit|Write|MultiEdit|NotebookEdit|Bash` (Claude) and `apply_patch|Edit|Write|Bash` (Codex) to `dkify hook plan-gate` (`context.py:22`). `plan_gate` (`hooks.py:568-597`) returns before loading config when `edited_paths(payload)` is empty (`hooks.py:569-570`): every `git commit` takes that exit today. The guard therefore runs first, before that return.
- Hook budget: 80 ms (`HOOK_BUDGET_MS`, `hook_slow` incidents). The branch is read from disk without git (`paths.current_branch`, `paths.py:136`, #510). Globbing `.dk/runs/*/swarm.json` on every call would scale with the number of runs (Nick's 008 has over fifty waves), so the guard reads one record, `.dk/runs/swarm-active.json`, and stats nothing else when it is absent.
- Decision: the record maps run id → `{feature, lead_branch, base, tasks_rel, lanes: {T: [paths]}}`. `swarm prepare` writes it (atomic replace) after the manifest; `amend` extends it; `merge` (on every exit, in its `finally`) and `abort` remove the run's entry. The hook validates an entry against `swarm.json` (`status == "prepared"`) only on the path where it would block or warn, and drops a stale entry.
- Path overlap uses the graph's rule (`graph.overlaps`, `graph.py:41`; a trailing `/` covers a subtree). `hooks.py` must not import `swarm` (1,002 lines) on the hook path; `graph` (which imports only `tasks`) is imported only when an active-wave entry exists.
- Once-per-session telling follows `not_judged` (`hooks.py:544-565`): a marker file keyed by session id and run, written best effort.
- Alternatives rejected: blocking every lead commit (blocks the deferral in the reproduction, which is legitimate); a git `pre-commit` hook (dkify does not own `.git/hooks`, which every worktree of a repository shares); refusing at `task verify` in the lane (too late: the base already moved).

## R2 — The merge's row rule

- `merge_lane` keeps the target's `tasks.md` (`git checkout HEAD -- tasks.md`, `swarm.py:641`) and `_lane_task_edits` (`swarm.py:651-658`) lists every row the lane added, removed or reworded, ignoring the checkbox; the tick goes in a separate commit (`swarm.py:806-814`).
- Three-way on one row: base = the row at `m["base"]`, lane = the row at `MERGE_HEAD`, target = the row at `HEAD` before the merge. Lane ≠ base and target = base (checkbox ignored) → adopt the lane's text. Both changed → keep the target's, warn (today's behaviour). This is exactly git's rule applied at row granularity, and it covers #873 (lead-approved own-row edits).
- Amendments recorded in `swarm.json` are additions to a declaration clause: applying them to whatever the target row is never conflicts, so they apply even when both sides changed the row.
- Writes go through `tasks.py` (the only module that parses `tasks.md`): `set_row(path, id, text)` (replace a row's text after its checkbox) and `add_files(path, id, paths)` (append backtick paths to the last ` — ` clause, or add one), both atomic like `tick` (`tasks.py:237-248`). The adopted text and amendments land in the tick commit, so the merge commit still carries the target's `tasks.md`.

## R3 — The nudge during a wave

- `decide` (`nudge.py:648-700`) runs `rails` before building the packet; only a `no_change` hold writes a history row (`nudge.py:673-675`), so a new `wave` hold that writes nothing never counts toward `max_consecutive`. A hold from the Stop hook notifies a human once per stall unless its rail is `stop` (`nudge.py:665-671`); `wave` joins that exception.
- "Unfinished" is `swarm.lanes(project, m)[t]["finished"]` (`swarm.py:179-202`): reported, verified done, setup failed or merged. Importing `swarm` happens only when a `prepared` manifest of the active feature exists (the same glob `read_runs` already does in the Stop hook).
- Sign of life: newest of the manifest's `created`, the lane's board lines' `ts`, and the lane's attempt rows' `ts`. Quiet limit: 3,600 s, a module constant (FR-013: no configuration key). Rejected: the worktree's file mtimes (a recursive walk does not fit the hook), the shell-tool verify timeout (it is capped at the tool's maximum, not a worker's working time).
- The packet: rows of a prepared wave leave `runnable`, `counts` gains `in_wave`, and `wave = {run, wave, lanes: [{task, state, attempts}]}` comes from `swarm.lanes`. The packet hash changes as lanes progress, which is right: progress inside a wave is progress.

## R4 — Core lines

`src/dkify` measures 18,397 non-blank Python lines on f87126ed against `CORE_LINES` = 20,000 (D-20261024-core-line-budget-20000). Estimates: Stage 1 about +95 (guard ~25 in `hooks.py`; record write/clear ~12, amend ~28, row rule ~14 in `swarm.py`; writers ~18 in `tasks.py`), Stage 2 about +22 (`nudge.py`). Feature total about +117, leaving about 1,486 free. Each code row records its measured count in its commit message. Other open features also spend from the same headroom (827 asks for its own ruling); the merge order is Nick's.

## R5 — Interactions

- 825-shared-tree-ownership Stage 2 (open) changes what `task verify` commits in the lead checkout; lanes still commit everything (`taskrun.py:841`). No conflict with this feature's files except `tests/acceptance/test_swarm.py`, where both add tests: merge order resolves it.
- #870/#846/#832 (lane gate concurrency) touch `gates.py` and `swarm.full_gates`, not the functions this feature changes.
- Doctor: no new code (the N1 trap of the 23 Oct re-baseline: a new doctor code breaks a guided upgrade from an older controller).
