# Implementation plan: Swarm wave integrity

**Feature**: `828-swarm-wave-integrity`   **Spec**: `spec.md`   **Date**: 2026-10-25

## Summary

Three gaps share one fact: while a swarm wave runs, nothing outside `swarm.py` knows it. This feature gives the wave a small active-wave record under `.dk/runs/`, written by `swarm prepare` and removed by merge and abort. The edit hook reads that one record to block lead edits to lane-declared files and to warn, once, about lead commits and `tasks.md` edits. A new `dkify swarm amend` records an approved declaration change, and the merge applies recorded amendments and adopts a lane's own-row edit when the lead left that row alone (git's three-way rule at row granularity). Stage 2 teaches the stop-hook nudge to see the wave from the same manifests: no stall handoff while a lane is alive, and wave rows never shown as runnable.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12 (stdlib only on these paths) |
| Primary dependencies | none new; PyYAML stays lazy and off the hook paths |
| Storage | `.dk/runs/swarm-active.json` (new, local, ignored by git like the rest of `.dk/runs/`); `swarm.json` gains `amendments` |
| Testing | pytest: `tests/acceptance/test_swarm.py` (real throwaway repos), `tests/unit/test_wave_guard.py` (new), `tests/unit/test_tasks_writers.py` (new), `tests/unit/test_nudge.py`, `tests/acceptance/test_hooks.py` (latency), `tests/unit/test_wave_guidance.py` (new) |
| Target platform | the dkify CLI and its Claude Code / Codex hooks, macOS and Linux |
| Performance goals | plan-gate p95 within `HOOK_P95_MS` × `SLACK` with and without an active wave (`test_plan_gate_p95_latency`) |
| Constraints | `CORE_LINES` = 20,000 (18,397 used); no doctor code (N1); no config key; `tasks.md` parsed and written only by `tasks.py`; children via `proc.run`/`git`; exit codes 0/1/2 |

## Principles check

- **1 Plan before code**: two stages, one PR each; every row declares its files.
- **2 Verify before done**: every behaviour has a red-first test from the reproductions; each stage ends with the full configured gate on its head. The guard warns and blocks; it never replaces the merge's own checks.
- **3 Portable, agent-native core**: the guard and the rail report and refuse; agents still run the wave. No model call is added (the wave rail removes one).
- **4 Predictable, atomic writes**: the record and `tasks.md` writes are temp-file-and-rename; the merge commit still carries the target's `tasks.md` and every row change goes in the tick commit.
- **5 Consumer contracts**: new CLI subcommand (`swarm amend`), new hook block and warning texts, new `swarm.json` key (`amendments`, additive), new packet keys (`wave`, `counts.in_wave`, additive). UPGRADING.md and CHANGELOG.md say so; `contracts/` fixes the shapes.
- **6 Optional integrations**: nothing hosted; nothing for consumers to configure.
- **Non-negotiable — budget authority**: the feature spends about +117 core lines from headroom Nick ruled on (D-20261024-core-line-budget-20000); it does not touch the budget.
- **Non-negotiable — truthful enforcement**: the guard is best effort on shell writes, exactly as plan-gate's Bash detection (#548); docs say "warns" and "blocks edits to lane files", nothing more.
- Tags: none active in this repository.

## Project structure

```
src/dkify/
  tasks.py        + set_row(path, id, text), add_files(path, id, paths): atomic row writers (Stage 1)
  swarm.py        + active-wave record (write at prepare, drop at merge/abort), amend(), own-row rule in merge_lane,
                    amendments applied with the tick, `swarm amend` subparser and handler (Stage 1)
  hooks.py        + wave_guard(root, payload), called first in plan_gate (Stage 1)
  nudge.py        + live_wave(project, feature), `wave` rail in rails(), `wave`/`in_wave` in build_packet,
                    `wave` exempt from the human notice in decide() (Stage 2)
  share/commands/dk-swarm.md   lead mid-wave rule, amend, own-row merge rule (≤ 9 KiB) (Stage 1)
tests/
  unit/test_tasks_writers.py   (new) writers (Stage 1)
  acceptance/test_swarm.py     amend, record lifecycle, merge row rule (Stage 1)
  unit/test_wave_guard.py      (new) hook guard behaviour (Stage 1)
  acceptance/test_hooks.py     p95 latency with an active wave (Stage 1)
  unit/test_wave_guidance.py   (new) rendered dk-swarm states the rules (Stage 1)
  unit/test_nudge.py           wave rail and packet (Stage 2)
capabilities.toml, CHANGELOG.md, UPGRADING.md
.dk/specs/828-swarm-wave-integrity/research/{baseline.md, red-first-T002.md, red-first-T003.md, red-first-T004.md, red-first-T011.md, local-proof-s1.md, local-proof-s2.md}
```

## Design

### Components

- **Active-wave record** (`swarm.py`) — `_active(project)` reads `.dk/runs/swarm-active.json` (`{}` when absent or unreadable); `_active_put(project, m, lanes)` and `_active_drop(project, run)` replace it atomically. `prepare` puts `{feature, lead_branch, base, tasks_rel, lanes: {T: [declared paths]}}` after `save_manifest`; `merge` drops the run in its `finally` once `status` leaves `prepared`; `abort` drops it. Contract: `contracts/active-wave-record.md`.
- **Amend** (`swarm.py`) — `amend(project, m, task, files)`: refuses (SwarmError → exit 2) unless `m["status"] == "prepared"`, the task is in the run, its worktree exists, each path is relative and inside the repository, and no path overlaps another lane's declared or amended paths (`graph.overlaps`). Then `tasks.add_files` on the lane worktree's `tasks.md`, `m.setdefault("amendments", {})[task]` gains the new paths, `save_manifest`, the record's lane list gains them, and one `swarm.amend` event. Already-declared paths are reported, not re-added. Contract: `contracts/cli-swarm-amend.md`.
- **Own-row rule** (`swarm.merge_lane`) — after the existing `git checkout HEAD -- tasks.md`: read T's row at base, at `MERGE_HEAD` and at `HEAD` through `tasks.parse_text`; when lane ≠ base and target = base (checkbox ignored), return the lane's row text as `adopt`; `_lane_task_edits` then excludes T's own row from the dropped list. Merge collects `adopt` per merged task and, in the tick step, calls `tasks.set_row` for each, then `tasks.add_files` for each recorded amendment, then `tasks.tick`; one tick commit, its message naming adopted rows and amendments.
- **Wave guard** (`hooks.py`) — `wave_guard(root, payload) -> int | None`, the first line of `plan_gate`. Absent record → `None` after one `exists()`. Otherwise, only when `paths.current_branch(root)` is an entry's `lead_branch`: (a) for each path from `edited_paths` that resolves inside `root` itself (not a nested lane worktree) and overlaps a lane path → validate the entry against `swarm.json` (`prepared`, else drop it) → print the block and return `BLOCK`; (b) a Bash command matching git's history verbs, or an edited path equal to the entry's `tasks_rel` → tell once per session per run (marker `.dk/runs/<run>/lead-told`, session ids one per line, written best effort) via the same stderr + `systemMessage`/`additionalContext` shape as `not_judged`; return `None` so the plan gate continues. `guards.plan_gate = "off"` turns the guard off too; the config is loaded only on the path where the guard would act, so the idle cost stays one `exists()`.
- **Wave rail** (`nudge.py`, Stage 2) — `live_wave(project, feature)`: for each `prepared` manifest of the feature (the glob `read_runs` already does), `swarm.lanes(project, m)`; returns `{run, wave, lanes: [{task, state, attempts}], live: [tasks unfinished with a sign of life within WAVE_QUIET_S = 3600]}` or `None`. `rails` returns `("hold", "swarm run R (wave N) in flight: T… working", "wave")` when `live` is non-empty, placed after the stop/blocker/signoff/close rails and before `per_hour`/`stalled`. `decide` leaves `wave` out of the human notice (`rail not in ("stop", "wave")`). `build_packet` removes wave rows from `runnable`, adds `counts["in_wave"]` and `wave`.

### Data model

- `swarm.json` (`dk.swarm-run.v1`): + `amendments: {task: [path, …]}` (optional; absent = none). Older runs read as none.
- `.dk/runs/swarm-active.json`: `{"schema": "dk.swarm-active.v1", "runs": {run: {feature, lead_branch, base, tasks_rel, lanes: {task: [path]}}}}`. Derived state: always rebuildable from prepared manifests; losing it only silences the guard.
- Nudge packet (`dk.nudge-packet.v1`): + `wave` (object or absent), + `counts.in_wave`. Additive.

### Interfaces

- `dkify swarm amend --run R --task T --add-file P [--add-file P …] [--json]` — `contracts/cli-swarm-amend.md`.
- plan-gate hook: new block text (exit 2) and once-per-session warning (exit 0) — `contracts/hook-messages.md`.
- `swarm merge` output: `adopted` and `amended` per lane in the `--json` result; human line `T001: adopted the lane's row (+ \`tests/test_a.py\`)`.

### Error handling

- Record unreadable or schema mismatch → treated as absent (silent guard), rewritten on the next prepare.
- Entry whose `swarm.json` is missing or not `prepared` → dropped by the hook (best effort, never a failed hook).
- Branch unreadable from disk → guard silent (fail open: the merge still refuses conflicts).
- Amend on a lane whose worktree vanished, a task not in the run, an unprepared run, an absolute or `..` path, an overlap → exit 2 with the reason; nothing written.
- Row rule: a row missing at base, lane or target (renumbered or deleted) → no adoption, today's warning.
- `swarm.lanes` failing inside the nudge (corrupt board line) → the rail returns `None` and the normal rails decide; the Stop hook never fails because of it.

## Testing strategy

| Requirement | Test (file) | Gate |
|---|---|---|
| FR-001, FR-003 | `test_a_lead_edit_to_a_lane_file_is_blocked` (Edit, Write, MultiEdit, Bash `echo > a.py`, Codex `apply_patch`), `test_an_amended_path_is_guarded`, `test_lane_worktree_edits_pass` (including a worker's `cd <lane> && echo > a.py` with the lead's cwd), `test_an_undeclared_path_passes`, `test_another_branch_passes`, `test_two_runs_are_guarded_independently`, `test_plan_gate_off_turns_the_guard_off`, `test_after_merge_or_abort_nothing_is_blocked`, `test_a_stale_entry_is_dropped` (`tests/unit/test_wave_guard.py`) | pytest |
| FR-002 | `test_a_lead_commit_mid_wave_is_told_once_per_session`, `test_a_lead_tasks_edit_is_told_once` (same file) | pytest |
| FR-004 | `test_plan_gate_p95_latency_with_an_active_wave` (`tests/acceptance/test_hooks.py`, `timing`) | pytest (`-m timing` leg) |
| FR-005 | `test_amend_extends_the_lane_row_the_run_and_the_record`, `test_amend_refuses` (parametrized: unknown task, unprepared run, missing worktree, absolute path, overlap with another lane), `test_amend_of_a_declared_path_changes_nothing`, `test_an_amendment_after_the_lane_finished_still_lands` (`tests/acceptance/test_swarm.py`) | pytest |
| FR-006, FR-007, FR-008 | `test_an_amended_declaration_and_a_lead_tasks_edit_both_survive_the_merge`, `test_a_lane_own_row_edit_is_adopted_when_the_lead_left_it_alone`, `test_both_sides_changed_the_row_keeps_the_target_and_applies_amendments`, control `test_lane_edits_to_other_rows_are_still_dropped` (`tests/acceptance/test_swarm.py`); writers in `tests/unit/test_tasks_writers.py` | pytest |
| record lifecycle | `test_prepare_writes_and_merge_and_abort_clear_the_active_record` (`tests/acceptance/test_swarm.py`) | pytest |
| FR-009, FR-011 | `test_a_live_wave_is_not_a_stall` (no handoff, no notify, no history row), `test_a_finished_wave_does_not_hold`, `test_a_silent_lane_past_the_quiet_limit_does_not_hold`, control `test_no_swarm_run_keeps_the_rails` (`tests/unit/test_nudge.py`) | pytest |
| FR-010 | `test_the_packet_leaves_wave_rows_out_of_runnable_and_shows_the_wave` (`tests/unit/test_nudge.py`) | pytest |
| FR-012 | `test_swarm_guidance_states_the_wave_rules` + planted body (`tests/unit/test_wave_guidance.py`), `tests/unit/test_skill_lint.py` (9 KiB) | pytest |
| FR-013, SC-004 | `test_core_line_budget`, `test_hook_and_version_paths_never_import_yaml`, `test_doctor_self_prints_the_ledger` (`tests/acceptance/test_budgets.py`) | pytest |

Red-first: each new test carries `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T0NN: …")`; a test that would fail by `AttributeError` or `ImportError` (the writers) first asserts the attribute exists. Controls that pass on main are committed unmarked. Each test row records its red run in its own `research/red-first-T0NN.md`.

## Rollout

- Stage 1 PR (closes #787, #873) then Stage 2 PR (closes #783), stacked on Stage 1. Nothing reaches consumers until Nick cuts the next release.
- A wave prepared by an older dkify keeps working (no record: no guard; no `amendments`: nothing to apply).
- Reversal: revert the PR; `.dk/runs/swarm-active.json` is ignored by the older code.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | D-20261025-swarm-active-record: one record under `.dk/runs/` for the hook | one `exists()` when idle fits 80 ms; manifests stay the truth | globbing manifests per hook call (scales with run count); reading `swarm.json` of every run |
| 2 | D-20261025-lead-guard-scope: block lead edits to lane-declared paths; warn once on history-changing git and `tasks.md` edits | edits to lane files always conflict; lead commits are often legitimate (deferrals) | block all lead commits; warn only; a git pre-commit hook |
| 3 | D-20261025-own-row-merge: adopt a lane's own-row edit when the target's row is unchanged since base; apply recorded amendments always | git's three-way rule per row; amendments are additions and never conflict | keep dropping (#873); take the lane's whole `tasks.md`; adopt any lane row edit |
| 4 | D-20261025-nudge-wave-rail: hold without a model call while a lane is alive (1 h quiet limit), no notice, no count | removes the false handoff without hiding a dead worker | count lane attempts as progress (still hands off on a slow lane); a config key for the limit (FR-013) |

## For Nick (the PR asks)

- New subcommand `dkify swarm amend` and a new plan-gate block for lead edits to a live lane's files. Recommended: accept; both are what #787 asked for.
- The merge now adopts a lane's own-row edit when the lead left that row alone (closes #873). Recommended: accept.
- Not in this feature: reusing the lane's verify result when the merged tree equals the verified tree apart from the row and the tick (Nick on #873: 37 of 39 waves). With this feature's row rule that condition becomes checkable; it changes what `swarm merge` verifies, so it needs Nick's call and its own feature.

## Risks

- A lead with a legitimate reason to edit a lane's file mid-wave is blocked — mitigation: the block names the way out (`swarm report --outcome abandoned`, `swarm abort`), and the lane's file is exactly where the merge would conflict.
- Bash write detection is best effort (`edited_paths`): a shell write it misses is not blocked — mitigation: the merge still refuses the conflict, as today.
- A subagent worker's hook payload may carry the lead's `cwd`: its Edit/Write paths are absolute and resolve to the lane project, and its shell commands run after `cd <worktree>` (the brief's Commands block), which the shell lexer follows — a relative shell write with no `cd` would be judged as the lead's. Mitigation: `test_lane_worktree_edits_pass` pins the `cd` case; the block text names the lane, so a misjudged worker reports it.
- `amend` racing a lane's own `tasks.md` write — mitigation: atomic replace; the run's record applies the amendment at merge regardless of the lane copy.
- The 1 h quiet limit is a constant — mitigation: the hold reason names the quiet lanes; revisit with data from Nick's waves.
- `dk-swarm.md` is at 8,332 of 9,216 bytes — mitigation: the guidance row replaces text rather than adding paragraphs; the lint test enforces the cap.
