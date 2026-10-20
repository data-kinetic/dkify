# Tasks: 739-feature-rename

<!--
Row grammar: `dkify path templates/tasks.md`.

Re-scoped against v3.9 on 2026-10-20. origin/main (36690320, v3.9.0) was merged into this branch at fe07f95e. v3.9 ships `dkify feature rename` (#705, 005 T009, commit 7446f0e5, merged in #744 fe501ff3, `src/dkify/features.py:150-208`). The open rows below are only what it leaves undone (research R11). The rows it made moot are in "Dropped against v3.9" at the end. T001–T005 landed before the merge and stay as they are.

Lanes:
- tests and ordinary code run on `mid`, with `premium` as the fallback;
- the records row (T017) runs on `premium`, because a wrong carry turns a held task runnable;
- docs run on `fast`, with `mid` as the fallback.

Red-first: T014 writes every new test before any code row. Each red test carries `@pytest.mark.xfail(strict=True, raises=AssertionError, reason="red until T0NN: …")`. It must fail by an assertion against v3.9's rename. So the tests check that a key or a line is present before they index it: a `KeyError` is not red. Each code row removes exactly its own markers. T014 records the red run in `research/red-first-v39.md`.

The gate is red on this branch until T014 lands. `test_feature_rename_cli.py::test_json_result_and_branch_commands` fails with `KeyError: 'from'` on v3.9's result, which is not the `AssertionError` its marker pins. So every code row needs T014.

Core budget (plan § Core budget), a hard gate:
- `src/dkify` is 15,075 non-blank lines against `CORE_LINES = 15100` at 36690320. Those 25 lines are shared by 739–743 and #792.
- This feature nets about +22: T015 −7, T016 +1, T017 +11, T018 +12, T019 +5.
- Every code row measures the count before it starts and puts the measured count in its commit message. The build stops before a row whose estimate would push `test_core_line_budget` over, and reports. No row edits `tests/acceptance/test_budgets.py`.

Order, after the budget decision of 20 Oct: T019 (+5) comes right after T016, ahead of T017 and T018, and T017 (+11) waits for the trim row T020 (−21), so the rows run T015, T016, T019, T020, T017, T018. Rows that do not fit under `CORE_LINES` when their turn comes stay unbegun with a budget blocker.

Gate on this shared machine: `PYTEST_XDIST_AUTO_NUM_WORKERS=2 uv run --frozen dkify task verify <T>`. Use this checkout's dkify, never the `dkify` on PATH, and never `dkify sync`. The merge of main makes `dkify tasks` print NOT VERIFIED until a green `dkify gates run` on this head (#708, `gates.py:600-631`). T013's full run clears it, and stage close needs that (`stage.py:317`).

Never push, open a PR or write to Plane.

References: contracts/cli.md, data-model.md, research.md R11–R12, quickstart.md.
-->

## Phase 1 — Setup

- [x] T001 [kind:setup] [model:fast] [fallback:mid] [intent:verify] Measure the baseline before any code and record it. Record: the non-blank line count of `src/dkify` at this branch's base (07e8476b) and on current `origin/main`; which of #739, #749, #750 and #743 have merged; `CORE_LINES` on each; this feature's estimate (plan § Core lines, about +100); and whether `test_core_line_budget` already fails at the base (it does not: 13,489 ≤ 13,500) (SC-006) — `.dk/specs/739-feature-rename/research/baseline.md`

## Phase 2 — Red-first tests for every story

- [x] T002 [kind:test] [model:mid] [fallback:premium] Write `tests/unit/test_feature_rename.py::test_line_rule_table`, marked `xfail(strict=True, raises=AttributeError)` until T006. It is a parametrised table over `features._classify(rel, lines, n, old, new, num)` with old `003-team-reports`, new `004-…` and num `003`, and its expected `(fixed, group, quoted)` per row: research R3's eight lines; a first-line `# Tasks: 003-…` (rewritten); the spec header line holding both `**Feature**:` and `**Branch**:` with the old name in backticks (only the Feature value changes); `memory/auto.json`'s `"feature": "003-…"`, and `analysis.json`'s `".dk/specs/003-…/spec.md"` (rewritten); a path on a line inside a fenced code block of a `.md` file (quoted); `003-…-extra` (not a path match); the same path under `tests/fixtures/`, `testdata/`, `__snapshots__/` and in `x.snap` (never rewritten, group fixtures); `tests/test_a.py`, `pkg/a_test.go`, `web/a.spec.ts` (tests); `docs/a.txt`, `README.md` (docs); `src/a.py` (code). Record the red run in `research/red-first-rule.md` (FR-003, FR-004, FR-005) — `tests/unit/test_feature_rename.py`, `.dk/specs/739-feature-rename/research/red-first-rule.md`
- [x] T003 [US1] [kind:test] [model:mid] [fallback:premium] Write `tests/acceptance/test_feature_rename_cli.py`. It runs the binary in a temp repo, with `DKIFY_HOME` in tmp, holding `003-team-reports` with spec, plan, tasks, `memory/context.md`, `memory/changelog.md`, `memory/auto.json` and `quickstart.md`. Its tests, marked `xfail(strict=True, raises=AssertionError)` until T007: `test_done_when_the_example_repository`: after `feature rename 003-… 004-…`: the folder moved, and the titles and the Feature value say `004-…`; the Branch value still says `003-…`; three planted files are byte-for-byte unchanged and each is listed under its group with `file:line`: `tests/fixtures/reports/board-comment-rpc.json` (title `probe: board comment (feature 003)`, plus `.dk/specs/003-…/` inside a JSON string), the quickstart's fenced `--title "probe: board comment (feature 003)"` command, and the changelog line recording `feature/003-…`; HEAD is exactly one new commit with the attribution, and `git status` is clean; `test_number_only_keeps_the_slug_and_none_takes_the_next_free`: `rename 003 004`, then `rename 004`, gives the next free number as `feature new` would; `test_paths_into_the_folder_follow_it`: a doc, a task row declaration, a code comment and another feature's notes are rewritten; a quoted path is listed and marked; an untracked doc outside the folder is listed and not rewritten; an untracked `memory/build.json` holding `"feature": "003-…"` moves with the folder, is rewritten, and stays untracked; a feature folder never committed is moved with no commit for it; `test_json_result_and_branch_commands`: `--json` gives the contract's keys and four groups; the branch is unchanged; no branch `004-…` exists; the two commands are printed. Also add the unmarked control `test_a_find_and_replace_would_break_these`. It applies a plain replacement of the name and of `feature 003` to the same repository, shows the three planted files changed, and is green now and after. Record the red run in `research/red-first-us1.md` (Done-when 1–2, US1, US2, US4, FR-001–FR-005, FR-008, FR-010, SC-001, SC-005) — `tests/acceptance/test_feature_rename_cli.py`, `.dk/specs/739-feature-rename/research/red-first-us1.md`
- [x] T004 [US3] [kind:test] [model:mid] [fallback:premium] Write `tests/acceptance/test_feature_rename_records.py`, reusing `test_task_loop.make_repo` and `test_merged_head_gates.project`/`verify`/`advance_main`. Its tests, marked `xfail(strict=True, raises=AssertionError)` until T008: `test_done_when_task_verify_works_under_the_new_name`: on branch `003-x`, verify T001 and fail T002 once with a red gate; `feature rename 003-x 004-x`; then, with no other command, `dkify tasks` names `004-x` with T001 landed, and `task begin T002` plus `task verify T002` commit with attempt number 2; `test_records_follow_and_others_stay`: a planted `blocked` attempt for T006 still holds it. Every moved line carries `renamed_from: "003-x"`. Every line of feature `002-y` is byte-for-byte the same. A `merged` manifest of `003-x` now names `004-x`; `test_merged_head_and_unverified_swarm_flags_follow`: after the rename, merging an advanced main makes `dkify tasks` print #708's NOT VERIFIED line, and a planted `unverified` manifest of `003-x` prints #666's line; `test_a_second_checkout_moves_only_its_records`: a second checkout (`git worktree add`) with its own attempts for `003-x` takes the rename commit. `feature rename 003-x 004-x` there prints the already-moved line, makes no commit, and moves its records. Record the red run in `research/red-first-us3.md` (Done-when 3, US3, FR-006, FR-007, FR-009, SC-002, SC-003) — `tests/acceptance/test_feature_rename_records.py`, `.dk/specs/739-feature-rename/research/red-first-us3.md`
- [x] T005 [US5] [kind:test] [model:mid] [fallback:premium] Write `tests/acceptance/test_feature_rename_refusals.py`, marked `xfail(strict=True, raises=AssertionError)` until T009; `test_each_refusal_changes_nothing` is parametrised over: the new folder exists; the new number is taken by a spec on a pushed and fetched branch `topic/x` (the message names the next free number); a bad new name; a dirty tracked file; an open task of another feature in this checkout; a `prepared` swarm manifest of the feature; a directory without git; a re-run after a move left uncommitted (the already-moved path with a dirty tree). Each case asserts exit 2, the contract's remedy text, and a snapshot of the tree, the index, HEAD and `.dk/runs/` identical before and after; `test_ambiguous_old_exits_1_and_a_failed_commit_puts_everything_back`: two `003-…` folders make `rename 003` exit 1 listing both. A `pre-commit` hook that exits 1 makes the rename exit 1, with the folder, the rewritten files, the index and the records as they were. Record the red run in `research/red-first-us5.md` (US5, FR-011, SC-004, research R8) — `tests/acceptance/test_feature_rename_refusals.py`, `.dk/specs/739-feature-rename/research/red-first-us5.md`
- [x] T014 [kind:test] [model:mid] [fallback:premium] Realign T003–T005's tests to v3.9's `feature rename` and the re-scoped spec, and record the red run (Done-when 1–3, US1–US5 as re-scoped, SC-001–SC-004) — `tests/acceptance/test_feature_rename_cli.py`, `tests/acceptance/test_feature_rename_records.py`, `tests/acceptance/test_feature_rename_refusals.py`, `.dk/specs/739-feature-rename/research/red-first-v39.md`

  Keep the example repository (`rename_repo`, `FILES`, `OUTSIDE`) and the unmarked control `test_a_find_and_replace_would_break_these`. In `tests/acceptance/test_feature_rename_cli.py`:
  - delete `test_done_when_the_example_repository`, `test_paths_into_the_folder_follow_it`, `test_a_folder_never_committed_moves_without_a_commit` and `test_json_result_and_branch_commands`;
  - add, unmarked and green on v3.9, `test_quoted_history_stays`: after `rename 003-… 004-…`, the folder moved, the fixture, the quickstart's fenced command and the changelog's branch line are byte-for-byte unchanged, and no file outside the folder changed (`git diff --name-only` names only the two folder paths);
  - add `test_headers_follow_in_the_template_form`, red until T016: every first-line title in the folder says `004-…`; `**Feature**: \`004-…\`   **Branch**: \`003-…\`` (dkify's own template form, `share/templates/spec.md:3`, which v3.9's rule misses because of the backtick);
  - add `test_every_other_match_is_listed_by_group`, red until T018. In the human output, the fixture is under `fixtures`, the quickstart command and the changelog line under `docs`, `src/app.py`'s two lines under `code`, `docs/notes.md` under `docs`, and an untracked `scratch.md` outside the folder under `docs`, each as `path:line: text`. `--json` gives `matches` with exactly the four groups, each hit `{path, line, text}`;
  - add `test_branch_is_left_alone_and_the_commands_are_printed`, red until T018: the branch is unchanged and no `004-…` branch exists. `--json` gives `branch` and `commands` = the commit of the staged move (`git commit -m "docs(004-…): rename feature 003-… to 004-…" -- .dk/specs/003-… .dk/specs/004-…`), `git switch -c 004-…` and `git push -u origin 004-…`, and the human output prints all three;
  - add `test_a_number_keeps_the_slug`, red until T019: `rename 003 004` makes `004-team-reports`, where v3.9 makes `003-004`.

  In `tests/acceptance/test_feature_rename_records.py`:
  - delete `test_merged_head_and_unverified_swarm_flags_follow` and `test_records_follow_and_others_stay`;
  - rewrite `test_done_when_task_verify_works_under_the_new_name`, red until T017: verify T001; fail T002 once and abandon it; `feature rename 003-x 004-x` on branch `003-x`; run the commit command the rename printed. Then, with no `--feature` and no `feature use`, `dkify tasks` names `004-x` with T001 landed, and `task begin T002` plus `task verify T002` record attempt 2;
  - add `test_held_and_awaiting_merge_survive_and_history_stays`, red until T017. Plant a `blocked` T003, an `awaiting_merge` T004 (a `done` attempt whose commit is not in HEAD) and a line of feature `002-y`. After the rename, `dkify --json tasks --feature 004-x` shows T003 `held` and T004 `awaiting_merge`. Every line that was in `tasks.jsonl` before is still there byte for byte, in order. Each appended line has `feature` `004-x` and `renamed_from` `003-x`. A second `feature rename 004-x 005-x` appends no second carried line for a task that already has one under its name. `report` counts no carried line as an attempt;
  - rewrite `test_a_second_checkout_moves_only_its_records`, red until T017: the second checkout takes the committed rename. Running `feature rename 003-x 004-x` there exits 0, prints `feature 003-x was already moved to 004-x here; carried 1 task record(s)`, changes no tracked file, and `--feature 004-x` then shows its T001 attempt.

  Delete `tests/acceptance/test_feature_rename_refusals.py`. Its cases are v3.9's refusals, tested in `tests/unit/test_feature_rename.py`, or are moot without a commit (research R11). Move one case into `test_feature_rename_cli.py`: `test_a_taken_number_is_refused_naming_the_next_free`, red until T019. A spec `004-elsewhere` on a pushed and fetched branch `topic/x` makes `rename 003-… 004-…` exit 1 with `number 004 is taken (a branch, the specs on a branch, or another worktree use it); the next free number is 005`, and leaves the tree, the index and HEAD as they were.

  Record the red run in `research/red-first-v39.md`: `uv run pytest -rx` of the two files, each red test's assertion message, and the green control and `test_quoted_history_stays`.

## Phase 3 — What v3.9's rename leaves undone

- [x] T015 [needs:T014] [kind:code] [model:mid] [fallback:premium] Trim before the additions. In `rename()`, replace the swarm-manifest scan (`features.py:172-178`) with one `next(…)` over `swarm.manifests(project)` (`swarm.py:120-130`), importing `swarm` beside `taskrun` (`features.py:168`). Drop the `glob` and `json` imports that only it used (`features.py:154-155`). The refusal text and its condition (`prepared` or `unverified`, of this feature) stay identical. `swarm.manifests` skips non-JSON files, as the loop did. `tests/unit/test_feature_rename.py::test_refuses_while_a_swarm_run_is_prepared` stays green unchanged. Expected −7 non-blank lines; measure and record it (SC-006). Also drop `cmd_add`'s unused `from dkify import config` (`tags.py:572`, ruff F401), −1 — `src/dkify/features.py`, `src/dkify/tags.py`
- [x] T016 [US1] [needs:T015] [kind:code] [model:mid] [fallback:premium] Headers in the template form: the backticked `**Feature**:` value and the first-line titles. Expected +1 (FR-003(a)) — `src/dkify/features.py`, `tests/unit/test_feature_rename.py`, `tests/acceptance/test_feature_rename_cli.py`

  In `rename()`'s Markdown loop (`features.py:188-192`):
  - let the `**Feature**:` rule take an optional backtick before the name (`^(\*\*Feature\*\*:\s*\`?)`), so `**Feature**: \`003-x\`   **Branch**: \`003-x\`` becomes `**Feature**: \`004-x\`   **Branch**: \`003-x\``;
  - add one rule for a first line that starts with `#` and holds the old name as a whole word (`\A(#[^\n]*?)<old>\b`).

  Extend `tests/unit/test_feature_rename.py`'s `feat` fixture with the backticked header and a `# Tasks: 003-old-name` first line, and assert both. Remove `test_headers_follow_in_the_template_form`'s marker.
- [ ] T017 [US3] [needs:T016,T020] [kind:code] [model:premium] [fallback:premium] The records follow, append-only: each task's latest attempt is carried to the new name, the active feature follows the branch, the attempt number survives, and a second checkout catches up (D-20261020-rename-carries-latest-attempts, data-model.md). Expected +11 (FR-006, FR-007, FR-009) — `src/dkify/features.py`, `src/dkify/taskrun.py`, `src/dkify/report.py`, `tests/fixtures/task-attempt.v1.json`, `tests/unit/test_runlog.py`, `tests/acceptance/test_feature_rename_records.py`

  The parts:
  - add `_carry(project, old, new) -> int` after `rename()`. For each task whose latest attempt under `<old>` (`runlog.latest_by_task`) has no attempt under `<new>` yet, it appends that line through `runlog.record_attempt` with `feature` `<new>` and `renamed_from` `<old>`, and returns the count. Existing lines are never rewritten;
  - call it after the move, and put `carried` in the result;
  - the already-moved path: before `resolve`, when `.dk/specs/<old>/` is absent and `.dk/specs/<new>/` exists (both full names), carry, point the active feature, and return `moved: false` with the contract's line;
  - point the active feature at `<new>` when it was `<old>` or the current branch is `<old>` (`features.py:199-206`; v3.9 only re-points a recorded `<old>`);
  - make the attempt number survive: in `taskrun._record` (`taskrun.py:577`), `prior` is the highest `attempt` already recorded for the task under the feature, instead of the count of its lines;
  - in `report.attempt_lines` (`report.py:234-247`), skip a line that has `renamed_from`, so `report` and `usage` (`usage.py:669`) never count a carried line as an attempt;
  - update the result's `note` to the contract's text;
  - pin `renamed_from` in `tests/fixtures/task-attempt.v1.json` and `FROZEN` (`test_runlog.py:11-12`).

  Remove T014's markers in `test_feature_rename_records.py`.
- [ ] T018 [US2] [US4] [needs:T017] [kind:code] [model:mid] [fallback:premium] List every match the rename left, by group, and print the commit of the staged move and the branch commands. Expected +12 (FR-005, FR-010, Done-when 2) — `src/dkify/features.py`, `src/dkify/cli.py`, `tests/acceptance/test_feature_rename_cli.py`

  The parts:
  - add the three group patterns of research R4 (fixtures, tests, docs; anything else is code), compiled at module level beside `FEATURE_DIR` (`features.py:12`);
  - after the rewrites in `rename()`, run one `paths.git(project, "grep", "-n", "-I", "-i", "-F", "--untracked", "-e", <old>, "-e", "feature <NNN>", ok=(0, 1))`. Group each `path:line:text` hit by the first pattern its path matches, and put `matches` (all four keys, each a list of `{path, line, text}`), `branch` (`current_branch`) and `commands` (the commit of the staged move, then `git switch -c <new>` and `git push -u origin <new>`, contracts/cli.md) in the result;
  - in `cli.py`'s rename branch (`cli.py:120-121`), print each non-empty group and its hits, then the branch line and the three commands, as contracts/cli.md states.

  Remove the markers of `test_every_other_match_is_listed_by_group` and `test_branch_is_left_alone_and_the_commands_are_printed`.
- [x] T019 [US1] [US5] [needs:T016] [kind:code] [model:mid] [fallback:premium] Renumber by number, never into a number another branch holds. Expected +5 (FR-001, FR-011) — `src/dkify/features.py`, `tests/acceptance/test_feature_rename_cli.py`

  In `rename()`, before the folder check (`features.py:160-167`):
  - a `<new>` of digits only keeps the slug: `004` → `004-<slug>`. v3.9 treats it as a slug and makes `003-004`;
  - when the number changes and `taken_numbers(project)` (`features.py:100-133`) holds it, raise `FeatureError` with the contract's text, naming the next free number as `create()` picks it (`features.py:127`). Share one helper with `create()` if that costs no lines.

  Remove the markers of `test_a_number_keeps_the_slug` and `test_a_taken_number_is_refused_naming_the_next_free`.

- [x] T020 [needs:T019] [kind:refactor] [model:mid] [fallback:premium] Trim `src/dkify` by 21 non-blank lines so T017 fits under `CORE_LINES`: apply the behaviour-preserving refactors of the local `core-trim` branch, the range `436236b9..b528bb69`, keeping each cut's pinning test. The range holds: `b57c711c` taskrun −4, `edb571f1` report −8, `8c1a9de0` report −4, `1e9f3fd9` cli and taskrun −3 and `b528bb69` taskrun −2, each after its own test commit (`443d9d77`, `b35db925`, `8a455412`, `fee12e14`). Apply it with `git cherry-pick --no-commit 436236b9..b528bb69` while this row is begun, and never as separate commits. Resolve a conflict with what this branch already holds, keeping both behaviours; if a test has to change beyond line counts, stop and report. It touches neither `features.py`, `taskrun._record` nor `report.attempt_lines`. Measure `src/dkify` before and after and put both counts in the commit message (SC-006) — `src/dkify/taskrun.py`, `src/dkify/report.py`, `src/dkify/cli.py`, `tests/unit/test_taskrun_units.py`, `tests/unit/test_report_tallies.py`, `tests/unit/test_cli_path.py`

## Phase 4 — Records

- [ ] T011 [needs:T019] [kind:docs] [model:fast] [fallback:mid] Record the change in UPGRADING and the capability ledger; on a conflict with #748, which edits both, keep both sides (FR-005, FR-006, FR-009) — `UPGRADING.md`, `capabilities.toml`

  The parts:
  - one UPGRADING bullet for the next release, beside `### 3.9: decision ids and merges of the default branch` (`UPGRADING.md:100-103`), saying that `dkify feature rename`:
    - takes the template's backticked `**Feature**:` value and the first-line titles;
    - renumbers by number, and refuses a number another branch holds;
    - carries each task's latest attempt to the new name, appended with `renamed_from`, while history keeps the old name;
    - lists every match it left, by group;
    - prints the commit for the staged move and the branch commands;
    - and that other checkouts run it once after taking the commit;
  - in `capabilities.toml`'s `[feature-numbers-and-rename]` (`capabilities.toml:861-869`), add the new test ids and extend the notes.

## Phase 5 — Polish

- [ ] T012 [needs:T011] [kind:code] [model:mid] [fallback:premium] Trim pass on T015–T019's `src/dkify` changes before the final proof. Read every added line for duplicated parsing, for helpers that existing code already covers (`runlog.latest_by_task`, `swarm.manifests`, `features.current_branch`, `create()`'s next-free rule), and for long conditionals. Remove what is avoidable, keep behaviour and tests identical, and record the per-row count against plan § Core budget, with what was looked at and kept (SC-006) — `src/dkify/features.py`, `src/dkify/cli.py`, `src/dkify/taskrun.py`, `src/dkify/report.py`, `.dk/specs/739-feature-rename/research/trim-pass.md`
- [ ] T013 [needs:T012] [kind:test] [model:mid] [fallback:premium] [intent:verify] Run the final local proof and record its evidence (SC-001–SC-004, SC-006) — `.dk/specs/739-feature-rename/research/local-proof.md`

  The parts:
  - `dkify gates run` once at 2 workers. It is the full gate and clears the merge's NOT VERIFIED line; `-m timing` runs serially;
  - `test_core_line_budget` green, and the measured non-blank delta against 36690320 (15,075). A red budget stops the row: report it, and never edit the budget;
  - `quickstart.md` by hand in a scratch repo, pasting the rename's output, the unchanged fixture, the commit command run, the continued `task verify T002` as attempt 2, the held T003 and the taken-number refusal;
  - `grep` showing that no hook module calls `features.rename`.

## Dropped against v3.9

v3.9 shipped `dkify feature rename` in 005 T009 (commit 7446f0e5, merged in #744 at fe501ff3). Line numbers are at 36690320.

| Row | What it was | Why it is dropped |
|---|---|---|
| T006 | `features._classify()`, the per-line rule: quote and fence counting, title, `**Feature**:`, JSON and path rewrites | v3.9 rewrites only inside the folder's own Markdown: `**Feature**:`, `**Feature dir**:` and `.dk/specs/<old>/` (`features.py:186-198`). Nothing outside the folder is rewritten, so the quote rule has nothing to protect; every match outside is listed instead (T018). T006's three attempts (two `gate_failed`, one abandoned at the merge) stay in the attempt log and in `refs/dkify/attempts/` as history. |
| T007 | `features.rename()` up to its commit: names, one `git grep`, `git mv`, the rewrites, one attributed commit, the CLI action | Met by v3.9: `features.rename` (`features.py:150-208`), the `rename` action, its positional and its name check (`cli.py:120-121`, `:235-237`, `:316-319`). v3.9 stages the move and does not commit it, and I keep that (D-20261020-rename-lists-matches): T018 prints the commit instead. |
| T008 | Records rewritten in place with `renamed_from`: attempts, `full-gates.jsonl`, swarm manifests, the active feature | Replaced by T017, which appends and keeps v3.9's rule that `tasks.jsonl` is append-only history (`features.py:151-153`). There is nothing to carry for full gates: v3.9's record is `full-gates.json`, keyed by head, not by feature (`gates.py:589-631`). Swarm manifests need nothing either: v3.9 refuses while a run of the feature is `prepared` or `unverified` (`features.py:172-178`), and `merged` or `aborted` runs change no state. |
| T009 | The refusals: `Refused` as exit 2, a dirty tree, no git, any open task, a prepared swarm run, a taken number, roll-back on a failed commit | Met by v3.9 for an existing folder or the same name (`features.py:165-167`), an open task of the feature (`:170-171`) and a prepared or unverified swarm run (`:172-178`), as `FeatureError` with exit 1 (`cli.py:124-126`). Moot without a commit: the dirty tree, the roll-back, and no git (v3.9 falls back to `os.replace`, `:183-184`). The taken number moves to T019, with exit 1 like v3.9's refusals. |
| T010 | `/dk-specify` names `feature rename` as the repair, and the skill lint's CLI map knows `rename` | Met by v3.9: `share/commands/dk-specify.md:19` and `tests/unit/test_skill_lint.py:22`. |

T002's `test_line_rule_table` went with T006. At the merge, main's own `tests/unit/test_feature_rename.py` (7446f0e5) replaced the file T002 wrote; T002's version is in history at 291b0daf.
