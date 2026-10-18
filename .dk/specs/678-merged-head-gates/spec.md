# Feature specification: a feature branch that takes in the default branch says NOT VERIFIED until every gate passes on the merged head

**Feature**: `678-merged-head-gates`   **Branch**: `678-merged-head-gates`   **Created**: 2026-10-18
**Input**: data-kinetic/dkify#708, "full gates on the merged head after the default branch is merged into a feature (as #666 does for swarm)". Philipp's chief-of-staff relayed it for planning only (Plane DKOSPLAT-122, 2026-10-18).

`dkify swarm merge` runs every configured gate on the merged head when the lanes ran only `[gates] lane`. A merge that is not green is NOT VERIFIED: `dkify tasks` flags it, `stage close` refuses and the dashboard marks it (#666, PR #694, `swarm.full_gates`). Nothing does the same when the default branch is merged into a feature branch, the usual way to bring a PR up to date. Every task passed its gates on the old base, and a conflict in meaning between the two sides shows only in a full run after the merge.

Seen in data-kinetic/rocksteady, feature 004, on 2026-10-14. All 28 tasks had passed. Merging main (`4230778`, #77) broke `test_guard_is_scoped_to_main`, and only a hand-run full suite caught it. The issue asks for:
- NOT VERIFIED from `dkify tasks`, `stage close` and PR preparation when HEAD gains a merge of the default branch after the last full-gates record;
- the flag to stay until every configured gate has recorded green on that head;
- optionally, a `dkify feature update` that merges the default branch and then runs the full gates.

Done when:
- an unverified merge of main shows NOT VERIFIED;
- a green full run on that head clears it;
- a red run names the failing gate.

Checked on `origin/main` `f6212585` (v3.8.1) on 2026-10-18: nothing records a verdict for a committed head outside a swarm run. `dkify gates run` writes gate logs and `gate.result` events keyed by run id only (`src/dkify/gates.py:582-623`).

## User scenarios

### US1 — Merging the default branch into a verified feature is flagged at once (P1)

A developer or an agent brings a feature branch up to date by merging the default branch in, or by rebasing onto it. Every task on the branch passed its gates on the old base. They need dkify to say plainly that the merged head is not verified before they close a stage or open a PR. A conflict in meaning between the two sides shows up only when every gate runs on the combination.

**Why this priority**: this is the failure the issue reports. Without it, a broken merged head looks finished, because every task row is ticked and green.

**Independent test**: in a temporary repository with a remote, verify two tasks on a feature branch. Advance the default branch and merge it into the feature. `dkify tasks` then prints a NOT VERIFIED line naming the default branch and the commit it came in at, and `stage close` refuses.

**Acceptance scenarios**:

1. **Given** a feature whose tasks were verified with every configured gate, **When** the default branch, advanced since, is merged into the feature and committed, **Then** `dkify tasks` prints `NOT VERIFIED: HEAD took in <default> at <commit> …`, and its JSON result carries the same line under `merged_head`.
2. **Given** the same branch rebased onto the advanced default branch instead of merged, **When** `dkify tasks` runs, **Then** it says NOT VERIFIED in the same way.
3. **Given** that NOT VERIFIED state, **When** `dkify stage close` runs for the current stage, **Then** it refuses with exit 2 and the same line, and **When** the dashboard is written, **Then** it shows the line.
4. **Given** that NOT VERIFIED state, **When** `dkify report log --md` builds the PR digest, **Then** the digest carries the line.

### US2 — One full run on the merged head settles it, and a red one names the gate (P1)

After the merge, the developer runs every configured gate once on the committed head. A green run clears the flag with no further step. A red run keeps it and names the gate that failed and why. A full run that already happened on a head containing the merge also counts, so the gates never run twice for one head. That covers a swarm merge's own full-gates run and a later task verified with every gate.

**Why this priority**: the flag is only useful if one ordinary action clears it and a failure says exactly what to fix.

**Independent test**: from US1's NOT VERIFIED state:
- `dkify gates run` on a clean tree with a failing gate leaves NOT VERIFIED and names that gate;
- after the fix is committed, `dkify gates run` green clears it;
- separately, verifying the next task with every gate clears it with no `gates run`.

**Acceptance scenarios**:

1. **Given** NOT VERIFIED after a merge, **When** `dkify gates run` runs every configured gate on a clean tree and they all pass, **Then** `dkify tasks`, `stage close`, the dashboard and the PR digest no longer say NOT VERIFIED.
2. **Given** NOT VERIFIED after a merge, **When** that run fails at gate `pytest`, **Then** every surface says NOT VERIFIED naming `pytest` and its reason (for example `pytest: exit 1`), and `dkify gates run` itself exits 1.
3. **Given** a red full run on the merged head, **When** a fix is committed and a later full run passes, **Then** the flag clears: the newest run decides.
4. **Given** NOT VERIFIED after a merge, **When** the next task is verified with every configured gate and committed, **Then** the flag clears without a `gates run`.
5. **Given** a swarm wave merged with `[gates] lane` after the default branch came in, **When** `swarm merge`'s own full-gates run passes on the merged head, **Then** the flag clears without a second run. **When** that run is red, **Then** the swarm's existing NOT VERIFIED line reports it, once.
6. **Given** `dkify gates run --only <gate>`, or a tree with uncommitted or untracked changes outside dkify's own pipeline paths (`.dk/specs/`, `.dk/memory/`, `.dk/plans/` and the like), **When** it runs, **Then** it records nothing for the head and says why, and the flag stays. **Given** only an uncommitted dkify checkpoint under the feature dir (for example `/dk-build`'s `memory/build.json`), **Then** the run is still recorded.

### US3 — No false alarms (P1)

People must be able to trust the flag. It must stay silent wherever the default branch did not bring new code into a head that was already verified.

**Why this priority**: a flag that fires on ordinary work gets ignored, and then it catches nothing.

**Independent test**: each of the following leaves `dkify tasks` without a NOT VERIFIED line:
- a fresh feature with no verified task;
- verified tasks with the default branch advanced but not merged;
- a merge of a sibling branch that brings no new default-branch commit;
- a swarm wave's lane merges;
- a fast-forward to the default branch;
- an amended last commit.

**Acceptance scenarios**:

1. **Given** a feature branch with no recorded full-gates run (only a spec commit), **When** `dkify tasks` runs, **Then** it prints no NOT VERIFIED line.
2. **Given** verified tasks and a default branch that has moved on but was not merged in, **When** `dkify tasks` runs, **Then** no NOT VERIFIED line.
3. **Given** verified tasks and a merge of another branch that contains no default-branch commit newer than the feature's base, **When** `dkify tasks` runs, **Then** no NOT VERIFIED line.
4. **Given** a swarm wave whose lanes ran every gate and were merged into the feature, **When** `dkify tasks` runs, **Then** no NOT VERIFIED line.
5. **Given** a branch with no commits of its own, fast-forwarded to the default branch, **When** `dkify tasks` runs, **Then** no NOT VERIFIED line.
6. **Given** a feature whose last task commit was amended, when earlier verified task commits on the same base remain in its history, **When** `dkify tasks` runs, **Then** no NOT VERIFIED line.

### US4 — Bring the branch up to date in one step (P3)

A developer wants one command that merges the default branch into the feature and then runs every gate on the result, so that the verified path is also the easy path. A conflicted merge stops, and dkify never resolves it.

**Why this priority**: US1–US3 already make the gap visible and closable with two commands that exist today, a merge and `dkify gates run`. This adds convenience. It also costs core lines that the budget does not have (see Assumptions).

**Independent test**: on a feature behind the default branch, `dkify feature update` merges the branch, runs every gate and records the run. On a conflicting change it aborts the merge, lists the conflicted paths and exits 1.

**Acceptance scenarios**:

1. **Given** a clean feature branch behind the default branch, **When** `dkify feature update` runs, **Then** the default branch is merged with a merge commit, every configured gate runs on the merged head, and the result is recorded as in US2.
2. **Given** a merge that conflicts, **When** `dkify feature update` runs, **Then** the merge is aborted, the conflicted paths are listed, no gate runs and the exit is 1, and nothing is resolved automatically.
3. **Given** a dirty tree, an open task, a swarm run of this feature still prepared or unverified, or no feature branch checked out, **When** `dkify feature update` runs, **Then** it refuses with exit 2 and changes nothing.

### Edge cases

- **The default branch is not known** (no `origin/HEAD`, `main` or `master`): no flag. Nothing can be compared, and that is the same answer `dkify tasks` gives today.
- **No merge base with the default branch** (unrelated histories): no flag.
- **The flag fires from records alone.** The records are local to a checkout (`.dk/runs/` is gitignored). A fresh clone or another checkout of the branch has none, so it shows no flag. The PR's CI, which runs the suite on the merged ref, stays the backstop there.
- **The whole feature history is rewritten** (for example squashed) and none of its recorded heads remain in HEAD's history since the fork point: NOT VERIFIED. No full run covers the rewritten head, so that is the fail-closed answer.
- **The last decisive run is unavailable or interrupted** (an environment fault, a signal, no gate-budget slot): it does not decide. The newest pass, fail or timeout run on the current base decides.
- **A merge of an unpushed local default branch that is ahead of `origin/<default>`**: compared against the remote-tracking default only. This is listed as a risk.
- **No gates configured**: `dkify gates run` on a clean tree still records a pass, with no gates. With nothing to run, the flag clears.
- **dkify's own uncommitted files**: an uncommitted file under `.dk/` does not stop a run being recorded, for example the `memory/build.json` checkpoint that `/dk-build` writes after every task and commits only at the stage close. These are the pipeline paths `task verify` already sets apart. Any other change does stop it.

## Requirements

### Functional requirements

- **FR-001**: The system MUST treat a feature's committed head as NOT VERIFIED when both hold:
  - the feature has a full-gates run recorded in this checkout;
  - no recorded full-gates run covers the head's current base, which is the newest default-branch commit the head contains (its merge base with the default branch).

  This covers a merge of the default branch and a rebase onto it. *(US1)*
- **FR-002**: A recorded full-gates run MUST count as covering the current base only when its head is that base commit, or a descendant of it that is also an ancestor of, or equal to, HEAD. Among the covering runs whose verdict is pass, fail or timeout, the newest decides: a pass clears and a fail or timeout keeps the flag. *(US1, US2, US3)*
- **FR-003**: Each of these MUST count as a full-gates run on the head named:
  - (a) `dkify gates run`, when every configured gate ran on a tree that is clean outside dkify's pipeline paths, with no `--only` and no `--base`; it records the run;
  - (b) the full-gates run of `dkify swarm merge`; it records the run;
  - (c) a task attempt recorded `done` with every configured gate, which means one with no `lane_gates`, for the commit it made.

  *(US2)*
- **FR-004**: A recorded run MUST carry the head, the feature, its source, the verdict, and the failing gate and its reason when it is not a pass. It is appended so that concurrent writers never tear a line. *(US2)*
- **FR-005**: These surfaces MUST show the NOT VERIFIED line while the head is not verified:
  - `dkify tasks`, in its human output and in the JSON result under `merged_head`, with its exit code unchanged;
  - `dkify stage close`, which refuses with exit 2;
  - the dashboard data and page;
  - the `dkify report log` digest, the PR body, in both JSON and markdown.

  *(US1, US2)*
- **FR-006**: When the newest covering run is red, the line MUST name the failing gate and its reason. When no run covers the base, the line MUST name the default branch, the base commit, and the command that clears it. *(US1, US2)*
- **FR-007**: The flag MUST stay silent when:
  - HEAD is contained in the default branch;
  - the feature has no recorded full-gates run in this checkout;
  - the default branch is unknown, or HEAD has no merge base with it;
  - a newer default-branch commit exists but was not taken in;
  - a merge brings in no default-branch commit newer than the feature's base;
  - swarm lane merges whose lanes' full runs cover the base.

  *(US3)*
- **FR-008**: A red full-gates run recorded by `dkify swarm merge` MUST NOT also produce this feature's NOT VERIFIED line. The swarm's own NOT VERIFIED line (#666) reports it once. *(US2)*
- **FR-009**: When `dkify gates run` records a run, its changed-only gates MUST check the branch's changes since the current base rather than an empty diff. Its result MUST say whether the run was recorded for the head and, when it was not, why: `--only`, `--base`, or an unclean tree. *(US2)*
- **FR-010**: The check MUST cost at most four git calls when the feature has recorded runs and none when it has none. It MUST NOT run on any hook path. *(US1, US3)*
- **FR-011**: The guidance that drives agents MUST give the verified path as the default:
  - after merging or rebasing the default branch, run `dkify gates run` in the foreground with `verify_timeout_ms` from `dkify --json gates list`;
  - a conflicted merge stops and is reported, never resolved by the agent;
  - before a stage close or a PR, the stage head's full run is `dkify gates run`, and `merged_head` in `dkify --json tasks` must be empty.

  This covers `/dk-build` stage exit and PR, and `/dk-implement`. *(US1, US2)*
- **FR-012**: The system SHOULD offer `dkify feature update`:
  - it refuses a dirty tree, an open task, a pending or unverified swarm run of the feature, or no feature branch;
  - it fetches the default branch unless told not to, warning when it is offline;
  - it merges the default branch with a merge commit;
  - on a conflict, it aborts the merge, lists the paths and exits 1, never resolving anything;
  - it then runs every configured gate on the merged head and records the run as in FR-003(a).

  *(US4)*

### Key entities

- **Full-gates run**: one run of every configured gate on a committed head. Its fields are when it ran, the head commit, the feature, its source (`gates run`, `swarm merge` or `feature update`), the run id, the verdict (pass, fail, timeout, unavailable or interrupted), and the failing gate and its reason. Recorded per checkout.
- **Current base**: the newest default-branch commit that HEAD contains, which is HEAD's merge base with the default branch. A merge or rebase of the default branch moves it, and a merge of another branch usually does not.
- **Covering run**: a full-gates run whose head lies on the ancestry path from the current base to HEAD, both ends included.
- **The NOT VERIFIED line**: one sentence, the same in every surface. It names either the base commit the default branch came in at with the command that clears it, or the failing gate and its reason.

## Success criteria

- **SC-001**: In a reproduction of #708, `dkify tasks` shows NOT VERIFIED immediately after the merge commit. The reproduction is a feature whose tasks all passed, with the default branch then merged in carrying a change that breaks a feature test. `stage close` refuses in the same state.
- **SC-002**: One green full run on the merged head clears the flag in every surface with no other step. A red one names the failing gate in every surface.
- **SC-003**: None of the six control scenarios of US3 shows NOT VERIFIED: zero false alarms.
- **SC-004**: No head is gated twice. When a swarm merge's full run, or a task verified with every gate, already passed on a head containing the merge, the flag is already clear.
- **SC-005**: The check adds at most four git calls to `dkify tasks`, `stage close`, the dashboard and `report log`, and none to any hook.
- **SC-006**: Whatever this feature adds to `src/dkify` fits the core line budget (`tests/acceptance/test_budgets.py::CORE_LINES`), or waits for a recorded owner ruling. The budget is never raised inside this feature.

## Assumptions

- **The flag is always on, with no opt-out key.** This matches #666, whose merged-head run is on whenever `[gates] lane` is set. A project with slow gates pays one full run per update of the default branch, and that run is the point of the feature.
- **The records are local to a checkout, under `.dk/runs/`, like `tasks.jsonl` and `swarm.json`.** A fresh clone shows no flag. The PR's CI is the backstop because it runs the suite on the merge ref, and `dkify check`, the CI entry, has no local records to read, so it is not a surface.
- **"PR preparation" in 3.8.1 means two things:**
  - `/dk-build` Phase 2 step 6, "Stage exit", which runs the full gate set on the stage's head and, with `[build] pr = "stage"`, pushes and opens a draft PR;
  - `dkify report log --md`, which builds that PR's body (`dk-swarm.md` calls it "the PR digest").

  Both are surfaces. No other PR step exists in core.
- **Every configured gate means `gates.configured()`, the preset plus `[[gates.extra]]`, exactly as `swarm.full_gates()` uses it.** Plugin gates such as Jev judge tasks, not heads.
- **`dkify swarm prepare` does not refuse on this flag.** The next wave's full lane runs, or the swarm merge's full run, is what clears it. Refusing would block the task that fixes the merged head.
- **The core line budget is 13,500, with 101 lines free at `f6212585`, and PR #712 claims about 61 of them.** The check, its record and the surfaces cost about 45 lines (research.md R6). That fits today but not after #712. `dkify feature update` costs about 40 more and is held for an owner ruling (US4).

## Clarifications

### Session 2026-10-18

- Q: Does a rebase onto the default branch count as "a merge of the default branch", or only a merge commit? → A: Both. The rule watches the head's current base, its merge base with the default branch, which a merge and a rebase both move. (source: assumption) — A rebase is the other usual way to update a PR, its tasks' recorded commits leave the history, and the semantic-conflict risk is the same. Watching merge commits alone would miss it.
- Q: Does `dkify gates run` on the merged head count as the full run that clears the flag? → A: Yes, when every configured gate ran on a clean tree with no `--only` and no `--base`. It then records the run for HEAD, and its changed-only gates check the branch's changes since the current base. (source: assumption) — It is the command `/dk-build`'s stage exit already runs. A dirty tree or a subset of the gates would be a verdict on something other than the committed head.
- Q: Does a later task verified with every gate, or a swarm merge's full run, clear the flag without a separate `gates run`? → A: Yes. A task attempt done without `lane_gates` and a recorded `swarm merge` full run both count, each for its head. (source: assumption) — Both ran every configured gate on a tree that contains the merge, and running the gates twice for one head wastes the shared gate budget (#666, `gate.wait`).
- Q: Where does the record live, and what does a checkout without it show? → A: Per checkout, in `.dk/runs/full-gates.jsonl`, beside `tasks.jsonl`. A checkout with no recorded run for the feature shows no flag. (source: assumption) — `.dk/runs/` is gitignored and per checkout, as for #666's `swarm.json`. A feature with no full run yet, such as a fresh spec commit, must not be flagged. The PR's CI covers a fresh clone.
- Q: Is `dkify feature update` built now, or only planned? → A: Planned in full and held behind an owner ruling on the core line budget. The default path is two commands the skills spell out: merge, then `dkify gates run`. (source: assumption) — About 40 core lines on top of the check's 45 does not fit even before #712. The objective, NOT VERIFIED until a green full run, is met without it.
