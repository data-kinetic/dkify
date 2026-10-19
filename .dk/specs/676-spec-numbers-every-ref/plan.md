# Implementation plan: `feature new` counts the specs on every branch it holds and names the branches it cannot read

**Feature**: `676-spec-numbers-every-ref`   **Spec**: `spec.md`   **Date**: 2026-10-18

## Summary

`taken_numbers()` (`src/dkify/features.py:100-111`) is rewritten.

- **Specs on every tip (US1)**: it reads `.dk/specs/` at every local and remote-tracking branch tip and at every origin live tip the clone holds. One `git cat-file --batch-check` answers two questions per distinct tip: is the commit here, and what is its `.dk/specs` tree? One `git show` then lists every distinct tree.
- **Unfetched branches (US2)**: live tips the clone does not hold are named in one warning.
- **Other worktrees (US3)**: spec directories in this clone's other worktrees are counted from disk.
- **What stays**: branch-name matching, the offline warning and the `create()` flow (`features.py:114-138`) are unchanged.
- **Supporting changes**: `paths.git` (`src/dkify/paths.py:86-92`) gains an `input` argument, because `cat-file` reads stdin. `/dk-specify` tells the agent to fetch first.

The key choice is batching. On dkify's own clone (153 refs) the spec read takes 3 git processes and 50 ms, where per-ref `ls-tree` takes 152 processes and 1,073 ms (research R2). The function grows from 12 to about 26 non-blank lines (research R1 prototype).

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | git (any version with `cat-file --batch-check`, tree `show` and `worktree list --porcelain`: ≥ 2.7). `--no-lazy-fetch` (2.44+) is deliberately not used (research R5) |
| Storage | N/A: reads git objects and directories only, writes nothing new |
| Testing | pytest. Unit tests per story in `tests/unit/test_feature_numbers.py` (US1, beside the #523 tests), `test_feature_numbers_unfetched.py` (US2) and `test_feature_numbers_worktrees.py` (US3), all using real temp repos via `_entries.git` and the `project` fixture. Black-box tests in `tests/acceptance/test_feature_numbers_refs.py` (the `dk` fixture runs the binary with a temp `DKIFY_HOME`) |
| Target platform | CLI (`dkify feature new`, used by `/dk-specify` and `/dk-auto`) |
| Performance goals | SC-004: at most 7 git calls in `taken_numbers`, whatever the ref count; under 200 ms beyond `ls-remote` on dkify's clone |
| Constraints | Core line budget: CORE_LINES = 13500 is never edited here, and this feature adds ≤ +20 (SC-006). `emit` for every message. `paths.git` for git calls. `features.resolve` untouched |

No `NEEDS RESEARCH` remains. R1–R8 in `research.md` resolve every unknown.

## Principles check

- **Plan before code**: this plan. Every code row is preceded by its red-first test row.
- **Verify before done**: each row ends with `task verify`, the repo's pytest gate. Red proofs use `xfail(strict=True)`, so the gate is green while the test is red (research R7). The final row runs the whole suite and the scratch repro.
- **Small, reviewable changes**: one function rewritten in three story-sized steps, a one-argument change to `paths.git`, one doc sentence and one UPGRADING bullet. It ships as one PR.
- **Say what you could not do**: unfetched branches are named, not skipped. An unreadable object store is warned. Uncommitted work on another machine is stated as a limit (spec Edge cases).
- **Leave the tree clean**: `feature new` writes nothing new. The tests use temp repos only.
- **Tags**: none are active in this repository (`check.require_tags = false`). The budgets are the gate: `tests/acceptance/test_budgets.py::test_core_line_budget`.

## Project structure

```
src/dkify/
  features.py        taken_numbers() lines 100-111 rewritten (docstring 101-102; line 110's single ls-tree replaced by
                     the batch). Reuses FEATURE_DIR (line 12) for spec names and all_features (line 23) for
                     worktrees; FEATURE_REF (line 97) and create() (lines 114-138) unchanged.
  paths.py           git() lines 86-92: keyword `input: str | None = None`, passed to subprocess.run (stdin for
                     `cat-file --batch-check`); every existing caller unchanged.
  share/commands/
    dk-specify.md    step 3 (lines 15-19): fetch origin before `feature new`; report the unfetched-branch warning.
tests/
  unit/test_feature_numbers.py               US1 unit tests added (red-first, strict xfail until T006); the three
                                             #523 tests unchanged.
  unit/test_feature_numbers_unfetched.py     NEW: US2 unit tests, the offline control and the dk-specify guidance
                                             assertion.
  unit/test_feature_numbers_worktrees.py     NEW: US3 unit tests.
  acceptance/test_feature_numbers_refs.py    NEW: both #704 Done-when bullets through the binary with --json, and
                                             the fetched control.
UPGRADING.md         one bullet in "What changed in 3.5, in one screen", before "**Removed:**" (line 152).
.dk/specs/676-spec-numbers-every-ref/
  evidence/red-first-us1.md, red-first-us2.md, red-first-us3.md, red-first-done-when.md
                             the `pytest --runxfail` failures each test row records on unchanged code (one file
                             per row, so the four red-first rows share a wave).
  evidence/verification.md   the baseline, the final suite, the core delta and the repro after the change.
  memory/changelog.md        a dated entry per row that changes behaviour.
```

There is no `capabilities.toml` row. The #523 fix (PR #636) added none, feature numbering is not a capability of plan-lazarus §8, and the tests run in the suite either way (Decisions #6).

## Design

### Components

- **`taken_numbers(project)`** (`features.py:100`). It returns `list[int]` as today. `create()` (`features.py:118`) is its only caller.
  1. `paths.git_root(project) is None` → `[]` (line 103-104, unchanged).
  2. `refs`: `git for-each-ref --format=%(objectname) %(refname:short) refs/heads refs/remotes`, giving `(sha, name)` pairs. This replaces line 105, which read names only.
  3. `remote`: `git ls-remote --heads origin` with a 10 s timeout, and the offline warning (lines 106-108, unchanged). `live` is the list of `(sha, name)` pairs from its lines, `name` without `refs/heads/`.
  4. `shas`: the distinct tips of `refs + live`, in order. The input to `paths.git(project, "cat-file", "--batch-check", input=…)` is `"<sha>\n<sha>:.dk/specs\n"` per tip.
     - If it returns `None`: warn "could not read .dk/specs on this clone's branches; …checked against branch names only" (FR-008), and treat the rows as empty.
  5. `missing`: the tips whose own row ends with ` missing` (even rows). `unfetched`: the sorted, de-duplicated names in `live` whose sha is missing.
     - If any: one `emit.warn(…, branches=unfetched)` (FR-003, FR-004).
  6. `trees`: the distinct object ids of the odd rows whose type is `tree`.
     - If any: `git show --no-color <trees…>`. Every line ending in `/` is a spec directory name (FR-001, FR-002).
  7. US3: `git worktree list --porcelain`. For each `worktree <path>` line, add `all_features(Path(path))` (FR-009). A missing directory yields `[]`.
  8. Return the numbers from branch names matched by `FEATURE_REF.search`, and from spec names matched by `FEATURE_DIR.match` (FR-005, FR-006).
- **`paths.git(root, *args, ok, timeout, input=None)`** (`paths.py:86`). `input` goes to `subprocess.run(..., input=input)`. When it is `None`, behaviour is unchanged: stdin is inherited, as for the 21 existing callers.
- **`/dk-specify` step 3** (`dk-specify.md:15-19`). Before `dkify --json feature new`: "`git fetch origin` first (skip it offline), so `feature new` can read the specs on every branch. If it still warns that origin has branches this clone has not fetched, report the warning with the feature you created." (FR-010)

### Data model

N/A. No persistent or shared data. The entities in the spec (taken number, branch tip, unfetched branch) are values computed inside one call.

### Interfaces

`contracts/feature-new.md` covers the sources, the call count and the warnings, with their exact text and JSON data. There is no new flag, config key, exit code or event kind.

### Error handling

| Failure (spec edge case) | Handling |
|---|---|
| Not a git repo | `[]`, as today (line 103) |
| No remote | `ls-remote` fails and `git remote` is empty, so no warning, as today. `live` is empty |
| origin unreachable | the offline warning, unchanged. `live` is empty, so no unfetched warning |
| Live tip not in the clone | named in the one unfetched warning. Its name still counts through `FEATURE_REF` |
| `cat-file` fails or times out (30 s; a treeless partial clone fetching on demand, research R5) | the FR-008 warning. Branch names still count |
| No tip holds `.dk/specs` | `git show` is not called. It must not be: `git show` with no object shows HEAD |
| Symbolic `origin/HEAD` | its sha is de-duplicated with the branch it points at |
| Stale remote-tracking ref | read like any tip, so its numbers count (spec Assumptions) |
| Registered worktree directory gone | `all_features` returns `[]` (`features.py:25` checks `is_dir()`) |

## Testing strategy

Red-first, as research R7 describes. Each test that fails on `f6212585` lands first with `@pytest.mark.xfail(strict=True, reason="#704: red until T0nn")`, and its row records `uv run pytest --runxfail <ids>` in its own `evidence/red-first-<story>.md`. The code row removes the markers of the tests it turns green. Controls carry no marker and pass before and after.

Files: *unit* is `tests/unit/test_feature_numbers.py`, *unit, unfetched* is `tests/unit/test_feature_numbers_unfetched.py`, *unit, worktrees* is `tests/unit/test_feature_numbers_worktrees.py`, and *acceptance* is `tests/acceptance/test_feature_numbers_refs.py`.

| Test (file) | Proves | Red on f6212585? | Turned green by |
|---|---|---|---|
| `test_a_spec_on_a_remote_tracking_branch_without_a_number_is_counted` (unit) | FR-001, SC-001: `origin/topic/x` with 007-x gives 008 | yes | T006 |
| `test_a_spec_on_a_local_branch_is_counted` (unit) | FR-001: `local/z` with 011-z gives 012 | yes | T006 |
| `test_a_tip_without_specs_changes_nothing` (unit) | control for FR-001: a branch with no `.dk/specs` leaves the number and adds no warning | no (control) | — |
| `test_a_spec_number_of_four_digits_counts` (unit) | FR-006: a `1000-x` spec on a fetched `origin/main`, not in this checkout, gives 1001. It is red today only because of the width: v3.8.1 reads that tree and drops the four-digit name | yes | T006 |
| `test_a_held_live_tip_outside_every_branch_is_read` (unit) | FR-002: `topic/y` fetched into `refs/dk-test/y` with its remote-tracking ref deleted, so only the live listing points at it. Its 009-y counts, and it is never named as unfetched | yes | T006 |
| `test_thirty_branches_cost_a_fixed_number_of_git_calls` (unit) | FR-002, FR-007, SC-004: 30 tips with distinct spec numbers give max+1, with ≤ 7 `paths.git` calls (counted by a monkeypatched wrapper) | yes (the number) | T006 |
| `test_unreadable_objects_are_warned` (unit) | FR-008: `cat-file` forced to fail (monkeypatched `paths.git`) gives the warning, and branch names still count | yes | T006 |
| `test_an_unfetched_head_is_named` (unit, unfetched) | FR-003, SC-002: `topic/y` pushed and not fetched, so one warning names it, the feature is created and the exit is 0 | yes | T007 |
| `test_the_unfetched_warning_carries_the_names_in_json` (unit, unfetched) | FR-004: JSON mode gives a warning event with `branches == ["topic/y"]` | yes | T007 |
| `test_a_fetched_clone_gets_no_unfetched_warning` (unit, unfetched) | control for FR-003: after `git fetch`, no warning | no (control) | — |
| `test_offline_gives_no_unfetched_warning` (unit, unfetched) | FR-005: offline gives the unchanged offline text and no unfetched warning; the existing `test_offline_falls_back_to_this_clone_and_says_so` stays as it is | no (control) | — |
| `test_dk_specify_fetches_before_feature_new` (unit, unfetched) | FR-010: the shipped `dk-specify.md` says `git fetch origin` before `feature new` and names the warning | yes | T008 |
| `test_an_uncommitted_spec_in_another_worktree_is_counted` (unit, worktrees) | FR-009: sibling worktree on `fix/w` with `020-w/` gives 021 | yes | T009 |
| `test_a_worktree_whose_directory_is_gone_is_ignored` (unit, worktrees) | control for FR-009 | no (control) | — |
| `test_done_when_one_topic_x_holding_007_picks_008` (acceptance) | SC-001 through the binary, `--json` result | yes | T006 |
| `test_done_when_two_an_unfetched_head_is_named` (acceptance) | SC-002 through the binary: the `warning` event names `topic/y`, exit 0; after `git fetch`, none | yes | T007 |
| `test_a_number_another_clone_pushed_is_skipped`, `test_every_feature_in_this_repository_resolves_by_its_number` (existing) | SC-005, no regression | no | — |

- **Gate**: the repo's one gate, `uv run pytest -n auto -m "not timing" -x` (`.dk/config.toml`), runs every row. On this shared machine, run it as `PYTEST_XDIST_AUTO_NUM_WORKERS=2`.
- **Budget**: `test_core_line_budget` is part of the gate. SC-006 is measured against 13,399 in T011.
- **Scratch repro (SC-003)**: re-run in T011 with `quickstart.md` steps 1–5.

## Rollout

- No migration, flag or config. The change is visible as a different number in the situations of research R1, plus two new warnings. UPGRADING says so.
- Ordering: this feature and PR #712 (674) both spend the core budget. If #712 merges first, about 40 lines stay free and this feature needs ≤ 20. If the siblings 677 or 678 merge first and spend it, T011 stops with a blocker for Philipp. CORE_LINES is not raised here (D004, D008).
- Reversal: revert the PR. Nothing persistent changes.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D020) | Read `.dk/specs/` at every local and remote-tracking tip and every held live tip, with one `cat-file --batch-check` and one `git show` of the distinct trees. Count other worktrees' spec directories from disk | #704. 3 processes and 50 ms against 152 and 1,073 ms on dkify's clone (R2). Covers the local-only 675 case (R4) | per-ref `ls-tree`; per-tree `ls-tree`; raw `cat-file --batch` parsing; remote-tracking refs only |
| 2 (D021) | An unreadable live branch is a warning naming every such branch. `feature new` never refuses and never fetches. `/dk-specify` fetches first | #704 asks for a warning. Offline already warns and proceeds. A fetch writes refs and adds network time | refuse (exit 2); auto-fetch; one warning per branch |
| 3 | `paths.git` gains `input` | `cat-file --batch-check` reads stdin. One keyword, every caller unchanged | `subprocess.run` inline in features.py (more lines, duplicates the timeout handling) |
| 4 | Spec names are parsed with `FEATURE_DIR`. Branch names keep `FEATURE_REF` | Spec dirs are defined by `FEATURE_DIR`. Widening `FEATURE_REF` would count 4-digit issue numbers in branch names (R6) | one regex for both |
| 5 | Red-first through `xfail(strict=True)`, removed by the code row | The gate is the full suite with `-x`. A red row could never land. Strict xfail makes the green gate prove the red (R7) | test and code in one row; a separate unmarked red commit |
| 6 | No capability-ledger row | #636 added none for #523. Feature numbering is not a §8 capability. Fewer shared-file conflicts with the parallel lanes | a new `[feature-numbers]` row |
| 7 | No `--no-lazy-fetch` | Apple Git 2.39 would exit 129 and lose the spec read. Treeless clones are bounded by the 30 s timeout and warned (R5) | `--no-lazy-fetch`; `GIT_NO_LAZY_FETCH` via a new `env` argument |

## Risks

- **Core budget contention** with #712, 677 and 678. Mitigation: ≤ +20 here, measured in every code row. On a breach: trim inside `taken_numbers` (for example, fold the worktree loop into the names comprehension). Otherwise stop with a blocker; never edit CORE_LINES.
- **Shared-file conflicts with sibling branches**: `UPGRADING.md` (every lane adds a bullet before "**Removed:**") and `.dk/memory/decisions.md` (D020–D021 appended). Mitigation: distinct D-numbers are reserved. The UPGRADING conflict is a trivial keep-both.
- **Noisy warning on a stale or single-branch clone**: CI checkouts may list dozens of unfetched branches. Mitigation: one line, sorted names. `/dk-specify` fetches first.
- **Treeless partial clones** may fetch on demand until the 30 s timeout (R5). Mitigation: the FR-008 warning. The follow-up is `GIT_NO_LAZY_FETCH` if it shows up.
- **`git show` output format**: a user config could add decoration. Mitigation: `--no-color`. Tree output has no decoration options. The test parses only lines ending in `/`.
- **Inflated numbers** from issue-numbered branches (R8): unchanged, recorded for a separate decision.
- **argv bound for `git show`**: one argument per distinct spec tree, about 41 bytes each. A clone would need about 25,000 distinct spec trees to reach macOS's 1 MB `ARG_MAX`. Accepted. The fallback, if ever needed, is `cat-file --batch` with tree parsing (research R2).
