# Research: 678-merged-head-gates

Base: `origin/main` `f6212585` (v3.8.1). All line numbers below are at that commit.

## R1 — What records a verdict for a committed head today

**Decision**: nothing outside a swarm run does. The feature adds one per-checkout record, `.dk/runs/full-gates.jsonl`. It also reads the task attempts that already ran every gate.

**Rationale**:
- `dkify gates run` (`src/dkify/gates.py:582-623`) runs the gates against the working tree and writes:
  - gate logs under `.dk/runs/<run_id>/gates/`;
  - one `gate.result` event per gate, keyed by run id only (`gates.py:530-536`).

  `emit.result` (`emit.py:56-61`) prints the verdict and logs nothing. No head, feature or verdict is kept.
- `swarm.full_gates()` (`swarm.py:681-711`) keeps its verdict, with `head`, in the run's `swarm.json` only. It is read through `swarm.unverified()` for the #666 surfaces.
- `task verify` (`taskrun.py:760-900`) records a `dk.task-attempt.v1` line. On green that line has `commit` and `gates`, and `lane_gates` only when a swarm lane ran a subset (`taskrun.py:816-822`). A `done` attempt without `lane_gates` therefore already says "every configured gate passed on the tree that became `commit`".

**Alternatives considered**:
- **Read `events.jsonl` for `gate.result` rows.** It has no head. It grows without bound, and every `dkify tasks` would scan it.
- **One file per head, `.dk/runs/full-gates/<sha>.json`.** A lookup needs one stat per commit on the ancestry path, which can run to hundreds.
- **Add pseudo-task attempts to `tasks.jsonl`.** It would pollute `report review`, the first-pass rate and the dashboard, and it breaks "attempts are task attempts" (`runlog.py:40-41`).

## R2 — The detection rule: the current base and the ancestry path

**Decision**: let `base` be `tags.default_branch()` (`tags.py:220-233`) and `fork` be `git merge-base HEAD <base>`, the newest default-branch commit HEAD contains. The rule:
1. If the feature has no recorded full-gates run, there is no flag.
2. If HEAD is an ancestor of `base`, there is no flag.
3. The covering heads are `{fork} ∪ git rev-list --ancestry-path fork..HEAD`.
4. Among the recorded runs whose head is covering and whose verdict is pass, fail or timeout, the newest by `ts` decides:
   - a pass clears;
   - a fail or timeout means NOT VERIFIED naming the gate, unless its source is `swarm merge`, whose red line #666 already prints;
   - no covering run means NOT VERIFIED, "HEAD took in `<base>` at `<fork>`".

**Rationale**:
- A merge of the default branch moves `fork` to the merged default commit, and so does a rebase onto it.
- A merge of a sibling branch, swarm lane merges and the default branch moving on without being merged leave `fork` where it was.
- The previous verified commits do not descend from the new `fork`, so the ancestry path excludes them, while any run on the merge commit or after it is included.
- One rule covers the merge, the rebase and the fast-forward with no first-parent walk.

**Bounded experiment** (2026-10-18). The scratch repository is outside the worktree, with a bare `origin`, plain git and a sketch of the rule in sh. The records are task commit shas.

| # | Scenario | Rule says | Expected |
|---|---|---|---|
| 1 | fresh feature, records on its two task commits | clear (record covers fork `150c3e1`) | clear |
| 1b | fresh feature, no records | clear (no records) | clear |
| 2 | main advanced, not merged | clear (fork unchanged) | clear |
| 3 | main merged in, only the old records | **NOT VERIFIED** (fork `ce8ed10`, no record since) | flag |
| 4 | after 3, a record on the merge commit | clear | clear |
| 5 | after 3, a task commit verified after the merge | clear | clear |
| 5b | after 4, a hand commit with no new record | clear (only merges raise it) | clear |
| 6 | merge of a sibling branch with no new main commit | clear | clear |
| 7 | swarm-style `--no-ff` lane merge, record on the lane commit | clear | clear |
| 8 / 9 | before / after `git rebase origin/main`, old record | clear / **NOT VERIFIED** (fork `7560b94`) | clear / flag |
| 10 | branch with no own commits, `merge --ff-only origin/main` | clear (HEAD is in origin/main) | clear |

Walking `rev-list --first-parent --merges --parents HEAD` on the same branch tells the three merges apart. The default-branch merge's second parent is reachable from `origin/main`, and the sibling and lane merges' second parents are not. A first-parent walk would catch merges but not a rebase, so the fork rule replaces it.

**Alternatives considered**:
- **Walk first-parent merges whose non-first parent is reachable from the default branch.** It misses a rebase, which leaves no merge commit and removes the tasks' commits. It also needs one `merge-base --is-ancestor` per merge.
- **Compare against the `pre_sha` of the tasks' attempts.** After a rebase those commits are gone. Unreachable shas make every comparison fail closed, but the message cannot say what happened.
- **Flag any head with no record.** A fresh feature with only a spec commit would be flagged, which fails US3-1.

## R3 — Which runs count, and `dkify gates run` as the full run

**Decision**: three sources count, each for its head:
- **(a) `dkify gates run`**: no `--only`, no `--base`, and a tree with no change outside dkify's pipeline paths. That means no entry of `working_changes(project, "HEAD")` falls outside `taskrun.is_pipeline` (`taskrun.py:86-87`), because `/dk-build` keeps `memory/build.json` uncommitted until the stage close (`dk-build.md:47-58`), and a strict clean check would never record during a build. On a clean tree its changed-only gates check `working_changes(project, fork)`, the branch's changes since the current base, instead of an empty diff.
- **(b) `swarm merge`'s full-gates run**: recorded from `swarm.full_gates()` once its results exist.
- **(c) A task attempt `done` with a `commit` and no `lane_gates`.**

A run that is not decisive (`unavailable`, `interrupted`) is recorded and ignored by the rule.

**Rationale**:
- On (a): the issue asks that the flag stay "until every configured gate has recorded green on that head". A dirty tree or a subset is a verdict on something else.
  - On a clean tree today, changed-only gates have nothing to check (`gates.py:443-449`: "nothing to check"), so a record would claim a vacuous pass.
  - Checking the branch's diff against its base is the meaningful set: the files the feature owns, under the merged code.
  - On a clean default branch, `fork` is HEAD and nothing changes.
- On (c): a task's gates ran on `pre_sha` plus the task's changes, which is the tree that became `commit`. `/dk-implement` step 3 stops on changes that are not the task's (`dk-implement.md:18`).
- (b) and (c) mean no head is gated twice (SC-004). That matters on a shared machine: the full run waits on the same gate budget as everyone else (`budget.hold`, `gates.py:452-458`, `gate.wait`).

**Alternatives considered**:
- **Only an explicit command counts.** A full-gate task verify after the merge would still leave the flag, which forces a redundant run.
- **Count `gates run` on a dirty tree, recording the tree hash.** No later surface can compare a tree hash with HEAD's ancestry, and the committed head is what the PR carries.

## R4 — The surfaces, and what "PR preparation" is in 3.8.1

**Decision**:
- `dkify tasks`: a human line, and `merged_head` in its JSON (`tasks_cli.py:111-120`).
- `stage close`: refuses with exit 2 (`stage.py:309-314`).
- The dashboard: `merged_head` in `build_dashboard_data()` (`report.py:770-870`) and a banner in the Pipeline panel (`dashboard.html:111-120`).
- The PR digest: `merged_head` in `log_digest()` and a line in `log_markdown()` (`report.py:473-509`).
- The guidance: `/dk-build` step 6 (`dk-build.md:42-45`) and `/dk-implement` step 1 (`dk-implement.md:22`).

**Rationale**: no core code prepares a PR. The PR step is `/dk-build` Phase 2 step 6, "Stage exit". It runs `dkify --json check` and "the full gate set once more on the stage's head", then with `[build] pr = "stage"` pushes and opens a draft PR whose body comes from `dkify report log --md` (`dk-build.md:42-45`). `dk-swarm.md:51` calls that "the PR digest". So the PR's body carries the line, and the skill stops on it.

**Alternatives considered**:
- **A leg in `dkify check`.** It is the CI entry (`check.py:1-12`), and CI has no `.dk/runs/`, so the leg would pass every time in CI and mean nothing. Locally, `/dk-build` step 6 already runs it beside the gate run this feature records.
- **`swarm prepare` refuses.** It would block the task, or the swarm merge full run, that clears or fixes the head. #666 refuses there only for a red swarm run, because the next wave would then build on a head known to be red.

## R5 — Cost and hook budget

**Decision**: at most four git calls, and none when the feature has no recorded run:
1. `merge-base HEAD <base>`;
2. `merge-base --is-ancestor HEAD <base>`;
3. `rev-list --ancestry-path fork..HEAD`;
4. `rev-parse` inside `default_branch`, only when `origin/HEAD` is not on disk.

None of these is on a hook path.

**Rationale**:
- Timed on the dkify worktree at `f6212585`: `rev-parse` 5.4 ms, `merge-base` 5.8 ms, `--is-ancestor` 6.3 ms, `rev-list --ancestry-path` 6.6 ms.
- `tasks_cli`, `stage.cmd_close`, `report.build_dashboard_data` and `report.log_digest` are commands. `grep` finds no caller of them in `hooks.py` or `nudge.py`. `dashboard --serve` rebuilds the data on each poll (`report.py:893-910`), and about 25 ms per poll is acceptable.

**Alternatives considered**: caching the verdict keyed by HEAD. Not needed at this cost, and a cache is one more file to keep true.

## R6 — Core line cost

**Decision**: about 45 non-blank lines for the check, the record and the surfaces, and about 40 for `dkify feature update`, which is held behind an owner ruling (D026).

**Rationale**: a sketch of the code, written in the scratchpad and not in the tree, counted 41 lines. The surface edits it lists as comments add about 5 more:

| Where | Lines |
|---|---|
| `gates.py`: `FULL_GATES`, `record_full()`, `merged_head()` | ~29 |
| `gates.cmd_run`: clean-tree record, the fork base for changed-only gates, the result line | ~6 |
| `swarm.full_gates`: record the run | 1 |
| `tasks_cli._tasks` | ~2 |
| `stage.cmd_close` | 3 |
| `report.py`: dashboard key and docstring, digest key, markdown line | ~4 |
| `runlog.py` docstring: the new file | 1 |

The budget is `CORE_LINES = 13500` (`tests/acceptance/test_budgets.py:16`), with 101 lines free at `f6212585`. PR #712 claims about 61 (D015), which leaves about 40. The check fits on today's main. It does not fit after #712 unless it finds about 5 lines of payback in the modules it touches. The sibling lanes 676 and 677 also need lines.

A raise is an owner ruling with its own `test(budget)` PR (D004; the raises recorded at `test_budgets.py:16-22`), never part of this feature. T012 measures the real count. If it is over, the feature stops before merging and asks.

**Alternatives considered**:
- **Put `feature update` in a shipped shell script, as `stage-evidence.sh` does (D005).** It needs `proc.run`, conflict listing and the gate runner, so a script would re-implement `gates run` badly. The two-command path in the skills already gives the default route for free.

## R7 — `dkify feature update`

**Decision**: specify it fully (`contracts/cli.md`) and hold it (the ruling row T013, then T014–T016) behind the owner's core line ruling. Until then, the default path is two commands that the skills spell out:
1. `git merge --no-edit <default>`, which stops on a conflict; never resolve the conflict for the person;
2. `dkify gates run`, in the foreground with `verify_timeout_ms`.

**Rationale**: the objective is NOT VERIFIED until a green full run, and US1–US3 meet it without the command. The command saves one step. It costs about 40 lines:
- the refusals: dirty tree, open task, pending or unverified swarm run, no feature branch;
- the fetch, with an offline warning;
- the merge through `proc.run`, since git hooks run;
- conflict listing and `merge --abort`;
- the shared run-and-record path.

The swarm rule carries over as is: a conflict is never resolved automatically (`dk-swarm.md:37`).

**Alternatives considered**:
- **Build it now and raise the budget.** It loosens a gate to get past a phase, which dk-auto forbids.
- **Drop it.** The issue asks for it as the default path, and Philipp's working rules say a gap is planned, not cut.

## R8 — Interactions

- **Gate budget (`DK_GATE_WORKERS`, `gate.wait`)**: `gates run` already holds a budget slot per gate (`gates.py:452-458`). Counting (b) and (c) avoids a second full run.
- **`merge_timeout_ms`**: unchanged. `swarm merge` keeps its own timeout from prepare. `gates run` and `feature update` use `verify_timeout_ms` from `dkify --json gates list` (`gates.py:578`), which already sums every gate, the budget wait and the teardown, capped at 600000 ms.
- **A swarm full run that already passed on the same head**: it is recorded as source `swarm merge`, so it covers the head and no second run is needed. A red one is #666's to report (FR-008).
- **Main checkout versus worktree**:
  - `.dk/runs/` is per checkout: `runlog.runs_dir(project)` is `project/.dk/runs` (`runlog.py:57-58`), the same place as `tasks.jsonl` and the lead's `swarm.json`.
  - Lanes' attempts are mirrored into the lead's `tasks.jsonl` at merge (`swarm.py:764-766`), so a lane's full run counts in the lead checkout.
  - The DK-OS connection (`paths.connection_root`) is not involved.
  - A feature moved to another checkout has no records there and shows no flag. That is listed under the spec's Assumptions.

## R9 — Where the code lives, and overlap with the sibling lanes

**Decision**: the record writer and the rule go in `gates.py`, the module that owns gate runs and verdicts. The surfaces call `gates.merged_head(project, feature)`.

**Rationale**:
- `swarm.py` is swarm-only.
- A new module would cost a docstring and imports in core lines.
- `gates.py` already imports `paths`. It imports `tags`, `runlog` and `features` lazily, inside the functions, which keeps import cycles out and the startup budget intact.

**Overlap**:
- The sibling lanes are 676, `taken_numbers()` in `features.py`, and 677, decisions as files, which touches the command bodies that write `decisions.md`.
- This feature reads `features.active()` without changing `features.py`.
- It does not edit `dk-stage.md` at all: `stage close` refuses on its own, and step 1 already says "report its reasons and stop".
- Its `dk-build.md` edit is in step 6 (lines 42-45), away from the decision line, `dk-build.md:47`.
- `capabilities.toml` gains test ids inside the existing `[implement-with-gates]` row rather than a new row appended at the end.
- `UPGRADING.md` gains one bullet in "What changed in 3.5, in one screen", as #694 did. A sibling appending there would conflict textually, and that is resolved by keeping both.
