# Implementation plan: Shared-tree ownership

**Feature**: `825-shared-tree-ownership`   **Spec**: `spec.md`   **Date**: 2026-10-21   **Re-baselined**: 2026-10-23 against `427a8b4e` (renumbered from 822; every code anchor holds)

## Summary

A task owns the paths its row declares, its feature's spec directory and the tick; `task verify` commits and rolls back only those, and names the rest. `swarm prepare` stops stashing: the lanes already start from HEAD in their own worktrees, and git itself refuses a merge that would overwrite uncommitted work or sweep staged changes into the merge commit, so dkify only has to keep such a lane and say why. The merged head's full gates run only on a clean tree. Removing the stash deletes more core lines than the ownership rule adds, so the feature is net negative (about −39 on `427a8b4e`; Stage 1 alone about −47).

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); runs on 3.14 |
| Primary dependencies | git (worktrees, merge, index); no new dependency |
| Storage | `.dk/runs/current/<T>.json` snapshot (unchanged), `.dk/runs/tasks.jsonl` attempts (one added field), `.dk/runs/<run>/swarm.json` (unchanged shape) |
| Testing | `uv run --frozen pytest`; black-box tests in `tests/acceptance/` with `DKIFY_HOME` in a temp dir |
| Target platform | the `dkify` CLI on macOS and Linux |
| Performance goals | none new: no extra git call per changed path (ownership is a string test on paths already listed) |
| Constraints | `CORE_LINES` = 18,350 with 26 free on `427a8b4e` (18,324 used); the feature ends at or below 18,324 (net about −39); `dk.task-attempt.v1` fields are only added; commits carry `.dk/memory/attribution.md`'s author and trailer |

No `NEEDS RESEARCH` remains: git's merge refusals were checked on 2026-10-21 (research.md R2).

## Principles check

- **1 Plan before code**: this plan; one task, one commit; two stages, one PR each (swarm first, then task ownership).
- **2 Verify before done**: every behaviour change has a red-first test row; the merged head's full gates keep judging integration, and refuse to judge a tree holding foreign work rather than pass it (FR-010). Ownership must not replace integration verification: a green task that left its own undeclared edit uncommitted is reported, not hidden.
- **3 Portable, agent-native core**: no hook-side edit log (rejected, research.md R1); the declaration clause the agent already writes is the record.
- **4 Predictable scaffolding**: dkify writes less into the user's tree (no stash, no rollback of unowned paths). Mutations stay scoped: `git commit -- <paths>` already takes a pathspec in verify.
- **5 Protect consumer contracts**: this changes what `task verify` commits for a row with undeclared edits, and removes `swarm prepare`'s stash. Both go in UPGRADING.md and CHANGELOG.md, and the PR asks Nick (below). A swarm run left `unverified` by the dirty-tree refusal blocks `dkify upgrade` activation until `swarm merge --run` passes (`upgrade._activity`, `upgrade.py:420-457`): UPGRADING.md says so. JSON output and the attempt record only gain fields (`unowned`); `swarm.json` keeps its `stash`/`stash_restored` keys (null/false for new runs).
- **6 Optional integrations**: plugin gates now receive the task's owned files as `DK_CHANGED_FILES` (a narrower, correct delta); no request key changes (D-20261018-plugin-delta-env).
- **Non-negotiables**: core budget held (net negative); no dependency; enforcement claims are tests.
- **Tags**: this repository has none active (`check.require_tags = false`); nothing to honour.

## Project structure

```
src/dkify/taskrun.py                     changes(): ownership rule, Changes.unowned, rollback lists cut to owned paths;
                                         verify(): empty-done wording, unowned warning + attempt field, no-declaration warning
src/dkify/swarm.py                       drop stash_save/_untracked_back/stash_restore; old_stash() note for older runs;
                                         full_gates() refuses a dirty tree; merge_lane() names foreign paths; docstring
src/dkify/nudge.py                       drop _stale_stashes(); swarm.stash events never reach the packet
src/dkify/share/commands/dk-implement.md step 3: only declared files are committed or rolled back
src/dkify/share/commands/dk-tasks.md     step 4: verify commits only declared files (the sentence it replaces is now false)
src/dkify/share/commands/dk-swarm.md     steps 1 and 5: prepare never touches your tree; a lane that would overwrite uncommitted work is kept
tests/acceptance/test_task_loop.py       FR-001–FR-007 tests (foreign staged, unstaged, new file; red; abandon; no declarations; empty done)
tests/acceptance/test_swarm.py           FR-008–FR-011 tests; the stash test rewritten
tests/unit/test_nudge.py                 stash-event tests replaced by "never in the packet"
tests/unit/test_ownership_guidance.py    new: the three skill bodies state the rule and never mention the stash
.dk/memory/lessons.md                    drop L-20261018-no-tracked-writes-mid-swarm (the code now prevents it)
capabilities.toml                        the renamed swarm test id; a `[shared-tree-ownership]` row
UPGRADING.md, CHANGELOG.md               the two behaviour changes
.dk/specs/825-shared-tree-ownership/research/  baseline.md, red-first.md, consumer-impact.md, local-proof.md
```

## Design

### Components

- **Ownership (`taskrun.changes`)** — today `owned(r)` keeps a non-pipeline path unless it is an undeclared sync-managed file (`taskrun.py:342-345`). Add one rule before that: when the row declares anything, a path that `declared_touched(declared, [r])` misses is not owned. `Changes` gains `unowned` (ordinary paths only: not pipeline, not sync-managed, which sync rewrites in the background and would be noise). `tracked` and `new_untracked`, which feed `plan_rollback` and `diff_text`, are cut to owned paths, so rollback, `save_attempt` and the captured diff never touch or copy another session's file. `touched` keeps everything: the declared-outputs check (`taskrun.py:807-816`) and the spec-directory commit (`:867`) read it.
- **Verify (`taskrun.verify`)** — the empty-done rejection (`:797-806`) names `ch.unowned` when it is non-empty ("changed none of its declared files; it changed only …"). On green, one `emit.warn` names the unowned paths and the fix (declare them), and `unowned` goes into the attempt (`v.record`) and the result. A row with no declaration clause keeps `owned` as today and gets one warning. `abandon` (`:943`) uses the same `changes()` and inherits the narrower rollback.
- **Swarm prepare** — delete `m["stash"] = stash_save(...)` (`swarm.py:546-547`); new manifests keep `stash: null`, `stash_restored: false`.
- **Swarm merge** — `merge_lane` is unchanged in mechanism: `git merge --no-ff --no-commit` refuses, before touching anything, over staged changes, over a modified path the lane changes and over an untracked path the lane adds (research.md R2), and dkify already records that lane as `merge_failed` and keeps its branch. The outcome line says the paths are uncommitted work dkify left alone. `full_gates()` returns an `error` verdict with the reason "the tree holds uncommitted or untracked work that is not the swarm's: commit or move it, then `dkify swarm merge --run <run>`" when `_dirty(project)`, without running a gate; `merge()`'s unverified re-run already refuses a dirty tree (`:768-771`).
- **Older runs** — `old_stash(m)` returns the note "an older dkify stashed your work for run <run> as '<message>' (<sha>): `git stash apply <sha>` once the tree allows it" when the manifest holds an unrestored stash; `merge`, `abort` and `status` print it (`emit.warn`) where they called `stash_restore` or printed the stash line.
- **Nudge** — `swarm.stash` events are dropped from the packet unconditionally; `_stale_stashes` and its git call go.

### Data model

N/A — no new entity is stored. `dk.task-attempt.v1` gains the field `unowned: [path]` (only when non-empty). `dk.swarm-run.v1` is unchanged in shape.

### Interfaces

- `dkify task verify <T>`: same exit codes. Green: commit = owned paths + spec-directory changes + tick. Human output adds `N changed file(s) the row does not declare were left as they are (not committed): …; declare them in T's row if they are its own`. JSON result adds `unowned`. Rejection text for an empty done names undeclared paths.
- `dkify task abandon <T>`: rolls back owned paths only.
- `dkify swarm prepare`: never stashes; refusals unchanged. JSON no longer emits a `swarm.stash` event.
- `dkify swarm merge|abort|status`: `stash_restored` stays in JSON (false/true/"missing" as recorded); the old-stash note is a warning line.

### Error handling

| Case | Handling |
|---|---|
| Foreign edit to a declared path | Indistinguishable: committed as the task's (spec edge case); documented in dk-implement. |
| The task's own undeclared edit | Left uncommitted and named; the next task's snapshot treats it as pre-existing dirt (`taskrun.py:330-332`), so it is never silently absorbed later. |
| Rollback over an unowned path | Impossible: the rollback lists hold owned paths only. |
| `git merge` refuses (foreign work) | `merge_failed`, branch kept, paths named, nothing changed (git aborts before writing). |
| Conflicting lane + unrelated foreign edits | `git merge --abort` (`reset --merge`) keeps unrelated unstaged edits; a planted test proves it. |
| Dirty tree at full-gates time | `error` verdict with the reason; run `unverified`; re-run after cleaning. |
| Older run with a stash | Named with the restore command; nothing applied automatically. |

## Testing strategy

Red-first, as 741 did: each new test carries `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T0NN: …")` until its change row removes the marker; the test row records the red run in `research/red-first.md`.

| Test (file) | Proves |
|---|---|
| `test_a_foreign_staged_edit_stays_out_of_the_task_commit` (acceptance/test_task_loop.py) | FR-001, FR-002, SC-001 (#754 negative reproduction) |
| `test_foreign_unstaged_edits_and_new_files_stay_out_of_the_task_commit` | FR-001, FR-002, SC-001 (#752) |
| `test_a_red_verify_leaves_foreign_edits_in_place` (staged and unstaged, parametrized) | FR-003, SC-002 |
| `test_abandon_leaves_foreign_edits_in_place` | FR-003 |
| `test_unowned_paths_are_named_in_the_result_and_the_attempt` | FR-004 |
| `test_a_row_without_declarations_keeps_todays_rule_and_warns` | FR-005 |
| `test_only_undeclared_changes_is_an_empty_done_that_names_them` | FR-007 |
| existing `test_pre_dirty_files_staged_adds_and_deletions`, `test_a_declared_file_already_changed_at_begin_is_committed`, `test_declared_new_files_written_before_begin_are_committed`, `test_declared_sync_managed_file_is_committed`, `test_a_declared_plans_file_is_committed_with_the_task`, `test_undeclared_sync_managed_change_is_not_absorbed_by_an_open_task` (controls, unchanged) | FR-006, SC-004 |
| `test_prepare_leaves_foreign_work_in_place` (acceptance/test_swarm.py) | FR-008, SC-003 |
| `test_merge_lands_lanes_beside_foreign_work_and_commits_none_of_it` | FR-009, SC-003 |
| `test_a_lane_that_would_overwrite_foreign_work_is_kept` (unstaged overlap, untracked overlap, staged elsewhere; parametrized) | FR-009 |
| `test_a_conflict_abort_keeps_unrelated_foreign_edits` | FR-009 |
| `test_full_gates_refuse_a_dirty_tree` (lane gates set) | FR-010 |
| `test_an_older_runs_stash_is_named_not_restored` (merge, abort, status) | FR-011 |
| `test_swarm_stash_events_never_reach_the_packet` (unit/test_nudge.py) | FR-011 |
| `test_skill_bodies_state_the_ownership_rule` (unit/test_ownership_guidance.py) | FR-012 |
| `tests/acceptance/test_budgets.py::test_core_line_budget` + the measured count against the base | FR-013, SC-005 |

Gate: this repository's configured gate (`uv run pytest -n auto -m "not timing" -x`) through `dkify task verify`. On a shared machine, start every verify and gate run through the machine's slot wrapper, as the lane's prompt says.

## Rollout

- Two stages, one PR each: Stage 1 = Phases 1–2 (swarm, closes #756), Stage 2 = Phases 3–4 (task ownership, closes #754 and #752; stacked on Stage 1). Swarm goes first because the configured gate runs `test_core_line_budget` on every task: the stash removal (≈ −50) must land before the ownership rule (≈ +8) or that row is red.
- From T006 on, this branch's own `task verify` uses the new rule: every later row declares every file it changes (they do).
- Reversal: revert the stage's PR. No data migration; attempts written with `unowned` stay readable by older dkify (unknown fields are ignored).
- Conflicts to expect: 743 changes only `config.py` and `gates.py`; #858 changes `lessons.md` lines 3–11 and 38–66 (not L-20261018 at 15–20) and appends to `decisions.md`; no code conflict. UPGRADING entries go after `UPGRADING.md:175`.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 | D-20261021-task-owns-declared-paths: a task owns its declared paths, its spec directory and the tick | the declaration clause is required and already drives graph, swarm and Jev | hook-recorded edits (80 ms budget, shell writes missed); refusing verify while undeclared paths changed (blocks on another session) |
| 2 | Undeclared changes on green are left uncommitted, warned and recorded | never commit or destroy work dkify cannot prove is the task's | going red (blocks the task on someone else's unfinished work) |
| 3 | D-20261021-swarm-never-stashes: prepare never touches the lead's tree; git's merge refusals protect foreign work | verified git behaviour; also protects work written after prepare | refusing prepare on any dirty tree (cannot protect later writes; blocks on scratch files) |
| 4 | Full gates on a dirty tree: `error` verdict, re-check later | reuses the existing unverified path | a temporary clean worktree per merge (setup cost every wave; kept as a follow-up) |
| 5 | Older runs' stashes are named, not restored | an automatic apply over a changed tree split the work in the #756 reproduction | keeping `stash_restore` (≈20 core lines for a transitional case) |

## For Nick (the PR asks)

- `task verify` no longer commits a changed path the row does not declare (a row with no declaration clause keeps the old rule). A consumer whose rows under-declare will see a warning and an uncommitted file instead of a silent commit. Recommended: accept; the dk-tasks rule already says to declare every file.
- `swarm prepare` no longer stashes. A lead with uncommitted edits to a file a lane changes now gets that lane kept (as with any merge failure) instead of a stash. Recommended: accept.

## Risks

- Under-declared rows in consumer repos now leave the task's own edits uncommitted — mitigated by the warning, the attempt field and the next task's pre-existing-dirt rule; listed in UPGRADING.md.
- `git merge --abort` with unrelated foreign edits: git documents that it cannot always reconstruct uncommitted changes — mitigated by git refusing up front any merge that touches them, and by a planted test of the unrelated case.
- Gates judge the working tree, including unowned paths, while the commit excludes them: a green task could commit a head that fails without the unowned file. Mitigated by principle 2 (merged-head and CI gates) and the warning naming the paths.
- Core lines: the estimate (taskrun ≈ +8, swarm ≈ −40, nudge ≈ −12) must be measured per row; a row that would leave `src/dkify` above the base's count stops before it lands.
