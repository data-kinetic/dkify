# Implementation plan: a feature branch that takes in the default branch says NOT VERIFIED until every gate passes on the merged head

**Feature**: `678-merged-head-gates`   **Spec**: `spec.md`   **Date**: 2026-10-18

## Summary

dkify starts keeping one short line per run of every configured gate on a committed head, in a per-checkout file, `.dk/runs/full-gates.jsonl`. Two things write it: `dkify gates run` on a clean tree, and `swarm merge`'s existing full-gates run (#666). It also reads the task attempts that already ran every gate.

One function, `gates.merged_head(project, feature)`, decides whether HEAD is NOT VERIFIED:
- it finds HEAD's current base, its merge base with the default branch;
- it asks whether a recorded full run covers that base, meaning its head lies on the ancestry path from the base to HEAD;
- the newest decisive covering run decides.

A merge of the default branch and a rebase onto it both move the base, so both are caught. Ordinary work never moves it: a sibling merge, lane merges, or main moving on.

The NOT VERIFIED line appears in:
- `dkify tasks` and the JSON key `merged_head`;
- `stage close`, which refuses with exit 2;
- the dashboard;
- the PR digest (`report log`).

The `/dk-build` and `/dk-implement` guidance makes "merge, then `dkify gates run`" the default path. `dkify feature update` is fully specified and held for an owner ruling on core lines (D026).

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | none new; git through `paths.git` (`paths.py:86-93`) |
| Storage | `.dk/runs/full-gates.jsonl` (per checkout, gitignored, append-only) — `data-model.md` |
| Testing | `uv run pytest`; black-box acceptance tests run the `dkify` binary in temp repos with a bare `origin` (`tests/acceptance/`), unit tests in `tests/unit/` |
| Target platform | the `dkify` CLI on macOS and Linux |
| Performance goals | ≤ 4 git calls per surface, none without recorded runs, none on a hook path (SC-005; research.md R5: ~6 ms per call) |
| Constraints | `CORE_LINES = 13500` (`tests/acceptance/test_budgets.py:16`), 101 free at `f6212585`, ~61 claimed by PR #712. Exit codes as AGENTS.md. Attempts schema add-only. Writes atomic or one `append_line`. Startup budget: module top-levels import only stdlib and dkify modules. |

No `NEEDS RESEARCH` remains: research.md R1–R9.

## Principles check

- **1. Plan before code**: this plan. Every behaviour change has a red-first test row.
- **2. Verify before done**: the feature itself is about verification. Each code row `[needs:]` its red test row, recorded red against unchanged `f6212585` with the expected failure.
- **3. Small, reviewable changes**: 12 runnable rows, one concern each, and one PR.
- **4. Say what you could not do**:
  - `dkify feature update` is held with its reason (T013–T016);
  - the budget situation is stated (R6), and T012 measures the real count and stops if it is over;
  - a fresh clone shows no flag, which the spec states.
- **5. Leave the tree clean**: records go to `.dk/runs/`, which is gitignored. `gates run` records only for a clean tree.
- **Active tags**: none. This repo's rules are its tests: the budgets, the capability ledger and the skill lint.
- **AGENTS.md**:
  - `emit` for every state change: `gates run` says whether it recorded.
  - Config: no new key, which is deliberate (spec Assumptions).
  - Writes: `append_line` with `sync=True`.
  - Children: only git, through `paths.git`. `feature update`'s merge goes through `proc.run` because git hooks run.
  - Exit codes: unchanged except `stage close` 2, which is a refusal, as in #666.

## Project structure

```
src/dkify/gates.py                 FULL_GATES, record_full(), merged_head() (new, after verdict(), gates.py:542-549);
                                   cmd_run (gates.py:582-623): clean-tree record, changed-only gates on the fork base,
                                   "recorded" in the result; register_cli --base default None (gates.py:633)
src/dkify/swarm.py                 full_gates (swarm.py:697-701): record_full(..., "swarm merge", ...) after the results
src/dkify/tasks_cli.py             _tasks (tasks_cli.py:111-120): the line in human output, "merged_head" in JSON
src/dkify/stage.py                 cmd_close (stage.py:309-314): refuse with exit 2 after the #666 swarm check
src/dkify/report.py                build_dashboard_data (docstring report.py:771-792, return dict report.py:848-868):
                                   "merged_head"; log_digest (report.py:473-487) "merged_head"; log_markdown
                                   (report.py:490-509) the bold line
src/dkify/runlog.py                module docstring layout (runlog.py:3-22): full-gates.jsonl
src/dkify/share/templates/dashboard.html   pipeline() (dashboard.html:111-120): the NOT VERIFIED banner
src/dkify/share/commands/dk-build.md       Phase 2 step 6 (dk-build.md:42-45): merge → `dkify gates run` → merged_head empty before close/PR
src/dkify/share/commands/dk-implement.md   loop step 1 (dk-implement.md:22): merged_head set → `dkify gates run` first
tests/acceptance/test_merged_head_gates.py (new) black-box: US1–US3 scenarios, gates run recording, surfaces, swarm
tests/unit/test_gates.py           record_full line shape and append; merged_head on a temp git repo (rule table R2)
UPGRADING.md                       one bullet under "What changed in 3.5, in one screen"
capabilities.toml                  [implement-with-gates] (capabilities.toml:206-228): the new test ids and a note
HELD (T013–T016): src/dkify/cli.py (the `feature` parser and dispatch, cli.py:97-115, 207-212), src/dkify/features.py (`update()`), src/dkify/gates.py (a shared run-and-record helper), tests/acceptance/test_feature_update.py,
                  tests/unit/test_skill_lint.py (CLI map: feature += update), the dk-build.md / dk-implement.md
                  lines naming `dkify feature update`, UPGRADING.md
```

## Design

### Components

- **`gates.record_full(project, results, head, feature, source, run_id)`**: appends one line to `.dk/runs/full-gates.jsonl` (`data-model.md`) with `emit.append_line(..., sync=True)`.
- **`gates.merged_head(project, feature) -> str | None`**: the rule in research.md R2. The reads come first and the git calls only when the feature has runs:
  - `runlog.read_jsonl(full-gates.jsonl)`, filtered to the feature;
  - plus `runlog.attempts(project, feature)` that are `done` with a `commit` and no `lane_gates`;
  - then `tags.default_branch()`, `merge-base HEAD <default>`, `merge-base --is-ancestor HEAD <default>` and `rev-list --ancestry-path`.
- **`gates.cmd_run`**:
  - `clean = not args.only and not args.base` and no entry of the existing `working_changes(project, "HEAD")` outside `taskrun.is_pipeline` (`taskrun.py:86-87`), so an uncommitted `/dk-build` checkpoint under the feature dir does not stop the record;
  - with no gates configured, the clean check and the record come before the early `return 3` (`gates.py:599-601`);
  - when clean, `changed = working_changes(project, fork)`;
  - after the gates, `record_full(..., features.active(project), "gates run", run_id)`;
  - the result says `recorded`.
- **`swarm.full_gates`**: one call to `record_full` with `verdict["head"]`, `m["feature"]`, `"swarm merge"` and `m["run"]`. It sits inside the `try`, after the results, so an exception records nothing, as now.
- **The surfaces**: `tasks_cli._tasks`, `stage.cmd_close`, `report.build_dashboard_data` and `report.log_digest` / `log_markdown` each call `gates.merged_head(project, feature)` once.
- **The guidance**: `dk-build.md` step 6 and `dk-implement.md` step 1.

### Data model

`data-model.md` defines the full-gates line, the attempt read as a run, and the derived state machine.

### Interfaces

`contracts/cli.md` gives the exact strings and keys for `tasks`, `stage close`, `gates run`, `swarm merge`, `dashboard`, `report log` and the held `feature update`.

### Error handling

- **Git fails** in `merged_head` (`paths.git` returns None): an empty fork, or no default branch, means no flag, because nothing can be compared. A failed `rev-list` gives an empty covering set, so with runs present the answer is NOT VERIFIED, which fails closed.
- **A torn or corrupt line** in `full-gates.jsonl` is skipped by `read_jsonl`.
- **`gates run` on a dirty tree, or with `--only` or `--base`**: it runs as today, records nothing and says why. Dirt only under dkify's pipeline paths (`.dk/specs/`, `.dk/memory/` and the like) does not count as dirty.
- **`gates run` interrupted** (`proc.Signalled` in the teardown): the gates' verdict still exists, so it is recorded. An interrupted gate's verdict `interrupted` is recorded but never decides.
- **`swarm.full_gates` raises before results**: nothing is recorded. The manifest's `error` verdict stands, as now.
- **Default branch unknown or no merge base**: no flag (spec edge cases).

## Testing strategy

Each code row has a test row written first, recorded red against unchanged `f6212585` with the stated failure, and `[needs:]`-linked.

| Test (file) | Proves | Red on `f6212585` because |
|---|---|---|
| `test_record_full_appends_one_line_per_run` (unit, `test_gates.py`) | FR-004 | `gates.record_full` does not exist (AttributeError) |
| `test_merged_head_rule_table` (unit, `test_gates.py`): the 11 R2 scenarios on a temp repo with a bare origin, records written as lines | FR-001, FR-002, FR-006, FR-007, SC-003 | `gates.merged_head` does not exist |
| `test_merged_head_ignores_a_red_swarm_run_and_undecisive_runs` (unit) | FR-008, edge cases | as above |
| `test_merge_of_main_is_not_verified_until_a_green_full_run` (acceptance) | US1-1, US1-3, US2-1, SC-001, SC-002 | `dkify tasks` prints no NOT VERIFIED and `stage close` proceeds to its task check |
| `test_rebase_onto_main_is_not_verified` (acceptance) | US1-2 | no line |
| `test_a_red_full_run_names_the_gate_and_the_newest_run_decides` (acceptance) | US2-2, US2-3, FR-006 | no line and no record |
| `test_gates_run_records_only_a_clean_full_run` (acceptance): `--only`, `--base` and a dirty tree outside `.dk/` all say "not recorded"; an uncommitted `memory/build.json` still records; the changed-only gate sees the branch diff | US2-6, FR-003(a), FR-009 | no `recorded` key, and the changed-only gate gets nothing to check |
| `test_a_full_task_verify_after_the_merge_clears_it` (acceptance) | US2-4, SC-004 | no line to clear (red on its first assertion) |
| `test_swarm_merge_records_its_full_run` (acceptance) | FR-003(b), FR-004 | no `full-gates.jsonl` |
| `test_a_swarm_full_run_counts_and_a_red_one_is_reported_once` (acceptance) | US2-5, FR-008, SC-004 | no `merged_head` key |
| `test_no_false_alarms` (acceptance): fresh feature, main moved but not merged, sibling merge, lane merges, fast-forward, amended last commit | US3, FR-007, SC-003 | **green on f6212585** (silence is today's behaviour). It is the control, and it must stay green after the change. Its planted counterpart is the merge test above. |
| `test_dashboard_and_pr_digest_carry_the_line` (acceptance) | US1-3, US1-4, FR-005 | no `merged_head` key |
| `test_skill_lint.py` (existing, unchanged) | FR-011's guidance names only real commands | — |
| `test_core_line_budget` (existing) | SC-006 | — |

How each check is proven to catch:
- The merge test plants the issue's failure: a gate that fails only when main's change and the feature's change are both present, implemented as a `[[gates.extra]]` shell gate that tests for both files. The test expects NOT VERIFIED, then a red `gates run` naming that gate, then green after a fix commit.
- The control test proves silence in the same repository shapes.

**Gate**: the repo's one gate, `pytest` in `.dk/config.toml`, runs `-n auto -m "not timing"`. Planning runs no gate. T012 runs it once for the whole feature, under the machine's gate budget.

## Rollout

- No migration: the file is created on the first recorded run.
- Existing checkouts:
  - task attempts recorded before the upgrade count, since they are `done` attempts without `lane_gates`;
  - a feature that merged main before the upgrade, and has done attempts only on the old base, shows NOT VERIFIED after the upgrade. That is correct, and one `dkify gates run` clears it.
- `gates run` on a clean tree now runs changed-only gates on the branch's diff. One UPGRADING bullet says so.
- Reversal: revert the PR. The `.jsonl` file is ignored by older dkify.
- `dkify feature update` lands only after an owner ruling (T013).

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D025) | NOT VERIFIED when no recorded full run covers HEAD's current base (`merge-base HEAD <default>`); covering = on the ancestry path base..HEAD; newest decisive covering run decides; records per checkout | One rule catches merge and rebase, ignores sibling and lane merges (R2, 11 scenarios) | First-parent merge walk (misses rebase); tasks' `pre_sha` (gone after rebase); flag any unrecorded head (fresh features) |
| 2 (D026) | `dkify gates run` on a clean tree (no `--only`/`--base`) is the head's full run and records it; `feature update` is specified and held for a core-line ruling; the default path is merge + `gates run` in the skills | Issue's "until every gate recorded green on that head"; the objective is met without the command; ~40 lines do not fit (R6, R7) | Build `feature update` and raise the budget (loosens a gate); drop it (a gap is planned, not cut); a shell script (re-implements the gate runner) |
| 3 | Task attempts `done` without `lane_gates`, and `swarm merge`'s full run, count as full runs | No head is gated twice (SC-004); the shared gate budget (R3, R8) | Only an explicit command counts |
| 4 | Code in `gates.py`; surfaces call `gates.merged_head` | gates own runs and verdicts; no new module cost; lazy imports keep startup clean (R9) | A new module; inside `swarm.py` (swarm-only) |
| 5 | Surfaces: `tasks`, `stage close`, dashboard, `report log`; not `dkify check`, not `swarm prepare` | PR preparation in 3.8.1 is `/dk-build` step 6 + `report log --md`; CI has no records; prepare refusing blocks the fixing task (R4) | A `check` leg; a prepare refusal |
| 6 | No config key; always on | Matches #666; a fail-open opt-out defeats the purpose (spec Assumptions) | `[gates] merged_head = true/false` |
| 7 | `gates run --base` defaults to None; on a clean full run changed-only gates check the diff since the fork | A record must not claim a vacuous pass of a changed-only gate (R3) | Record with an empty changed set |
| 8 | Do not edit `dk-stage.md`; edit `dk-build.md` only in step 6 | `stage close` refuses on its own; keeps clear of 677's decision-line edits (R9) | A dk-stage.md sentence |

## Risks

- **Core line budget.**
  - The check is about 45 lines. It fits on `f6212585`, but not if PR #712 (about 61) lands first; the sibling lanes 676 and 677 also need lines.
  - Mitigation: T012 measures the count and stops before merge if it is over. The ruling goes to Philipp or Nick (held row T013), and the budget is never raised here.
- **The records are local to a checkout.** A fresh clone or another checkout shows no flag.
  - Mitigation: the PR's CI runs the suite on the merge ref. The spec states the limit, and UPGRADING repeats it.
- **The ts ordering assumes one machine clock** (`%z` local offsets).
  - Mitigation: all records come from one checkout on one machine. A timezone change between runs could misorder two runs on the same head, and the next run corrects it.
- **A local default branch ahead of `origin/<default>`.**
  - When `origin/HEAD` exists, the check compares only with the remote-tracking branch, so merging unpushed default-branch commits is not seen.
  - Mitigation: a protected default branch has no local-only commits in a PR workflow. This is listed under the spec's edge cases.
- **Rewriting the whole feature history** (a squash) raises NOT VERIFIED without a merge of main.
  - It fails closed, and one `gates run` clears it. The message says "a merge or a rebase", which is close enough to tell the person what to run.
- **Conflict with sibling branches.** `UPGRADING.md` (an appended bullet) and `capabilities.toml` (a row edit) may conflict textually with 676 and 677. The fix is to keep both sides; the numbers and ids differ.
