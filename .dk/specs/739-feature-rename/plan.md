# Implementation plan: rename or renumber a feature without rewriting the history it quotes

**Feature**: `739-feature-rename`   **Spec**: `spec.md`   **Date**: 2026-10-20

## Summary

`dkify feature rename <old> [<new>]` is a fourth action of the existing `feature` command. One function, `features.rename()`, does it in this order:
1. it resolves the names, and refuses what would lose work or collide;
2. it scans the repository once with `git grep` for the old name and for `feature <NNN>`;
3. it decides each matching line with one rule (research R3): rewrite only a first-line title, a `**Feature**:` value, dkify's JSON in the folder, or an unquoted path into the folder, and never in a fixture;
4. it moves the folder with `git mv`, writes the rewritten lines, and commits exactly those paths with the project's attribution;
5. it carries this checkout's records (attempts, full-gates runs, swarm manifests, the active feature) over to the new name, keeping `renamed_from`.

Every other matching line is printed as `path:line: text`, grouped as fixtures, tests, docs or code. The branch is left alone, and the commands for a new one are printed.

Run again where the folder has already moved, the command only carries the records over. That is how a second checkout catches up.

The issue's "graph adopted again" has no 3.8 equivalent. The records are what a renamed folder loses (R1). Carrying them is what makes `task verify` work under the new name with no manual step.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | none new; `paths.git` for reads (`paths.py:86-92`), `taskrun.git` for the commit (`taskrun.py:61-73`, `proc.run`, hooks), `taskrun.attribution` (`taskrun.py:183-192`), `features.resolve`/`taken_numbers`/`set_active` (`features.py:66-133`), `swarm.manifests`/`save_manifest` (`swarm.py:120-145`), `runlog.runs_dir` (`runlog.py:58-59`) |
| Storage | no new file; values changed in `.dk/runs/tasks.jsonl`, `full-gates.jsonl`, `<run>/swarm.json`, `active-feature`; `renamed_from` added to `dk.task-attempt.v1` (`data-model.md`) |
| Testing | `uv run pytest`; black-box acceptance tests run the `dkify` binary in temp repos (`tests/acceptance/`, helpers from `test_task_loop.py` and `test_merged_head_gates.py`); a unit table for the line rule (`tests/unit/`) |
| Target platform | the `dkify` CLI on macOS and Linux |
| Performance goals | one `git grep`, one `git mv`, one `git commit`, one `git status`; `taken_numbers` (up to 7 git calls, #704) only when the number changes or is picked. Not on any hook path. |
| Constraints | `CORE_LINES = 13500` (`tests/acceptance/test_budgets.py:16`): 13,489 used at 07e8476b, so this feature (about +100) fails `test_core_line_budget` until #743 raises it to 15,000, which Philipp accepted; the budget is never edited here. Exit codes per AGENTS.md. Writes temp then `os.replace`. Module top level of `features.py` stays light: the plan gate imports it (`hooks.py:482-486`). |

No `NEEDS RESEARCH` remains: research.md R1–R10.

## Principles check

- **1. Plan before code**: this plan. Every behaviour change has a red-first test row.
- **2. Verify before done**: each code row `[needs:]` its test row. The test rows commit strict-xfail tests, recorded red against the unchanged code with the expected failure. Each code row removes exactly its markers. The planted violations are the issue's three rocksteady cases (US2), a find-and-replace control (T003), and one planted condition per refusal (T005). The four test rows run in one wave; the four code rows run in order, because they share `features.py`.
- **3. Small, reviewable changes**: 13 rows in 9 waves, one concern each; one PR.
- **4. Say what you could not do**:
  - the core cost is stated per area (R9), and T013 measures it;
  - records in other checkouts move only when that checkout runs the command, and the output says so;
  - plugins' own records are not touched, and UPGRADING says so.
- **5. Leave the tree clean**:
  - the rename is one commit holding exactly the move and the rewrites;
  - a failed commit puts everything back;
  - every refusal changes nothing (SC-004, tested by a snapshot of the tree and `.dk/runs/`).
- **Active tags**: none. This repo's rules are its tests: the budgets, the capability ledger and the skill lint. This plan extends the ledger and the lint's CLI map.
- **AGENTS.md**:
  - the command registers in the existing `feature` parser, and the new positional has `--help` text;
  - `emit.event("feature.rename", …)` and `emit.result`, with `--json`;
  - features resolve through `features.resolve`;
  - attempts are rewritten in place, not recorded, so no new attempt is invented, and the schema gains a field and renames none;
  - no new config key;
  - children: the commit runs through `taskrun.git` (`proc.run`), because hooks run. Reads go through `paths.git`.

## Project structure

```
src/dkify/features.py      class Refused(FeatureError) after FeatureError (features.py:15-16); after create()
                           (features.py:130-154): the group patterns, _classify(rel, lines, n, old, new, num) -> (fixed, group,
                           quoted), and rename(project, old, new) -> dict: resolve and refuse, git grep, classify, git mv,
                           write, commit (taskrun.git + taskrun.attribution), roll back on GitError, carry the records,
                           set_active; imports of json, os, config, runlog, swarm, taskrun, gates inside rename()
src/dkify/cli.py           cmd_feature (cli.py:97-116): the rename branch, its human report from the result, and exit 2 for
                           features.Refused; the feature parser (cli.py:207-212): "rename" in the choices, a second optional
                           positional `to` with --help, the help line; the name check (cli.py:286-287): rename needs <old>
src/dkify/share/commands/dk-specify.md   step 3 (dk-specify.md:15-19): a number found taken later is repaired with
                           `dkify feature rename <feature>`
tests/unit/test_feature_rename.py              (new) the line rule as a table: R3's eight lines, headers, the Branch value,
                           JSON values, fences, apostrophes, a longer name, fixture and group paths
tests/acceptance/test_feature_rename_cli.py        (new) US1, US2, US4: the rocksteady fixture repository, the number-only and
                           next-free forms, paths outside the folder, the printed groups, the branch, one commit, a clean tree
tests/acceptance/test_feature_rename_records.py (new) US3: task verify under the new name, attempt count, a held task, #708's
                           flag after a merge of main, #666's unverified swarm run, other features' lines byte for byte,
                           the already-moved path in a second checkout
tests/acceptance/test_feature_rename_refusals.py (new) US5: each refusal exits 2, names its remedy, and changes nothing; an
                           ambiguous <old> exits 1; a failing pre-commit hook exits 1 and puts everything back
tests/fixtures/task-attempt.v1.json   + "renamed_from"
tests/unit/test_runlog.py  FROZEN (test_runlog.py:11-12) + "renamed_from"
tests/unit/test_skill_lint.py  CLI map (test_skill_lint.py:22): "feature" gains "rename"
UPGRADING.md               one bullet after #704's (UPGRADING.md:154)
capabilities.toml          a new [feature-rename] row before [attribution] (capabilities.toml:321)
.dk/specs/739-feature-rename/research/   baseline.md, red-first-*.md, trim-pass.md, local-proof.md (evidence)
```

## Design

### Components

- **`features.Refused(FeatureError)`**: a precondition the rename will not work around. `cmd_feature` maps it to exit 2. Every other `FeatureError` keeps exit 1, as `feature use` has today (`cli.py:112-114`).
- **`features._classify(rel, lines, n, old, new, num)`**: one matching line's verdict: the rewritten text (or the same), its group, and whether it is a quoted path. It is pure, so the unit table drives it without git:
  - the group is the first of fixtures, tests or docs whose path pattern matches, else code (R4);
  - quoted means an odd count of `"` and of non-apostrophe `'` before the path match, plus backticks outside `.md`, or an odd count of fence lines above it in a `.md` file (R3);
  - the rewrites follow FR-003, in this order: dkify's JSON in the folder, then the first-line title or the `**Feature**:` value in the folder, then an unquoted path, never in a fixture.
- **`features.rename(project, old, new)`**:
  1. **Names.** `moved` = no `.dk/specs/<old>/` but a `.dk/specs/<new>/`. Otherwise `<old>` goes through `resolve`. `<new>` is completed from digits, or from `create`'s next-free rule (`features.py:134-135`).
  2. **Refusals** (FR-011): a bad or equal name; the folder exists; a changed number held by `taken_numbers`; no git; tracked changes (`git status --porcelain --untracked-files=no`), on both paths; any open task (`taskrun.open_tasks`); a `prepared` swarm run of `<old>`.
  3. **Scan.** `git grep -n -I -i -F --untracked -e <old> -e "feature <num>"` (exit 1 means no match). Each file is read once for its lines. An untracked hit outside the folder is never rewritten (FR-003(c)). One `git ls-files` over the rewritten outside paths keeps only tracked ones for the commit (R2).
  4. **Apply**, unless `moved`: `git mv` (`os.rename` when the folder holds no tracked file, R7), write each rewritten file (temp, then `os.replace`), and commit with `taskrun.git(project, "commit", "-q", "-F", "-", [--author], "--", .dk/specs/<old>, .dk/specs/<new>, *tracked_outside)` and the message of R8. On `gates.GitError`, write the originals back, `git mv` back, and raise a `FeatureError` with the git error (exit 1).
  5. **Records** (data-model.md): `tasks.jsonl` and `gates.FULL_GATES` are rewritten line by line, with the size re-check. Then `swarm.save_manifest` for each manifest of `<old>`, and `set_active(new)` when the recorded one was `<old>`, or the branch is `<old>`.
  6. **Result**: `emit.event("feature.rename", …)`, then return the result dict of `contracts/cli.md`.
- **`cli.cmd_feature`**: calls `rename` and renders the human report of `contracts/cli.md` from the dict: the header, records, the grouped matches, the branch commands and the other-checkouts line.
- **`/dk-specify` step 3**: one sentence, saying that a number found taken later is renumbered with `dkify feature rename <feature>` (FR-012).

### Data model

`data-model.md`: what each record gains, what is history, what is refused, and the rewrites in the folder.

### Interfaces

`contracts/cli.md`: the usage, the exit codes, the exact human lines, the JSON result, the event, the refusal messages and the commit.

### Error handling

- **`<old>` unknown or ambiguous**: `resolve`'s `FeatureError`, exit 1, listing the features. This is rocksteady's case after the merge, where both `003-…` folders exist; the full name works.
- **Refusals**: exit 2, an `error` event naming the remedy, nothing changed.
- **The commit fails** (a hook, a lock): the files and the folder are put back, the records are untouched, exit 1.
- **A record file changes size during the rewrite**: it is re-read and redone, up to three times, then exit 1 naming the file. The commit is already made, and a re-run (the already-moved path) finishes the records.
- **`git grep` fails** (not exit 0 or 1): a `FeatureError` before anything changed, exit 1.
- **Interrupted between the move and the commit**: the tree is left dirty, and a re-run refuses until the person commits or restores it; the dirty check runs on the already-moved path too (spec edge cases).
- **A folder with no tracked file**: `os.rename`, both folder paths out of the pathspec, and no commit when nothing tracked was rewritten (R7).
- **A non-UTF-8 file with a match**: `git grep -I` skips binary files. Text is read with `errors="replace"`, and such a file is only listed, never rewritten. Rewritten files are those whose matched line changed, and they are written back from the decoded text.

## Testing strategy

Each code row has a test row written first. Its tests are committed `xfail(strict=True, raises=…)` and recorded red against the unchanged code with the stated failure.

| Test (file) | Proves | Red on 07e8476b because |
|---|---|---|
| `test_line_rule_table` (unit, `test_feature_rename.py`): R3's eight lines; the first-line title; `**Feature**:` changed with `**Branch**:` kept; JSON value and path; fenced block; apostrophe; `003-x-extra` not matched; fixture and group paths | FR-003, FR-004, FR-005 | `features._classify` does not exist (`AttributeError`) |
| `test_done_when_rocksteady_fixture_repository` (acceptance): the folder and headers move; the three planted facts are byte-for-byte unchanged and listed under their groups; the fixture with a path inside a JSON string is unchanged and listed; one commit; a clean tree | Done-when 1–2, US1-1, US1-2, US2-1–3, SC-001, SC-005 | `feature rename` is not a choice: argparse exits 2, and the folder assertion fails (`AssertionError`) |
| `test_a_find_and_replace_would_break_these` (acceptance control): the same repository with a plain `sed` replacement shows each of the three facts changed | the planted facts catch a replace-all | **green on 07e8476b by design**: it is the planted violation's control and stays green |
| `test_number_only_keeps_the_slug_and_none_takes_the_next_free` (acceptance) | US1-4, FR-001 | as above |
| `test_paths_into_the_folder_follow_it` (acceptance): a doc, a task row declaration, a code comment, another feature's notes, an untracked file outside (listed only) | US1-3, US1-5, FR-003(b)(c) | as above |
| `test_json_result_and_branch_commands` (acceptance) | US2-4, US4, FR-005, FR-010 | as above |
| `test_done_when_task_verify_works_under_the_new_name` (acceptance): verify T001, fail T002, rename on branch `003-x`, then `tasks` shows the new name, `task begin/verify T002` commits as attempt 2 | Done-when 3, US3-1, US3-3, SC-002 | no rename, so the T002 verify runs against the old folder and the assertions on the new name fail |
| `test_records_follow_and_others_stay` (acceptance): a planted `blocked` T003 stays held; `renamed_from`; other features' lines byte for byte; a manifest of `<old>` renamed | US3-2, US3-4, FR-006, SC-003 | as above |
| `test_merged_head_and_unverified_swarm_flags_follow` (acceptance): after the rename, merging an advanced main shows #708's line for the new name; a planted `unverified` manifest shows #666's line | US3-5, FR-007 | as above |
| `test_a_second_checkout_moves_only_its_records` (acceptance): a `git worktree` of the repo takes the commit; the same command there commits nothing and moves its records | US3-6, FR-009 | as above |
| `test_each_refusal_changes_nothing` (acceptance, parametrised): taken folder; number taken on a pushed branch (with the next free number named); bad new name; dirty tracked file; open task; prepared swarm run; no git. Each case snapshots the tree and `.dk/runs/` before and after | US5-1–4, FR-011, SC-004 | argparse rejects `rename` with its own message: the remedy text is missing (`AssertionError`) |
| `test_ambiguous_old_exits_1_and_a_failed_commit_puts_everything_back` (acceptance): two `003-…` folders; a pre-commit hook that exits 1 | US5-5, R8 | as above |
| `test_fixture_pins_the_field_names` (existing, extended with `renamed_from`) | data-model | `renamed_from` is not in the fixture (`AssertionError`) |
| `test_only_known_cli_commands` (existing skill lint) | FR-012 names a real command | turns red if `dk-specify.md` names `feature rename` before the map has it; the map change and the body change land in one row |
| `test_core_line_budget` (existing) | SC-006 | fails after this feature until #743 (accepted) |

How each check is proven to catch:
- the rocksteady test plants the issue's three facts, plus a fixture holding an unquoted path;
- the control test shows a replace-all changes them, so the rename test is red for any implementation that rewrites more than FR-003;
- each refusal case plants its condition, and asserts both the exit and the unchanged snapshot;
- the records tests plant a `blocked` attempt, a red-making merge of main and an `unverified` manifest, each of which a rename that dropped the records would turn silent.

**Gate**: the repo's one gate, `pytest` in `.dk/config.toml` (`-n auto -m "not timing"`). Planning runs no gate. T013 runs it once for the feature at 2 workers, and the timing tests serially.

## Core lines

| Area | Lines added |
|---|---|
| `features.py`: `Refused`, the group patterns, `_classify` | 22 |
| `features.py`: `rename`: names, scan, rewrite, `git mv`, commit, roll back | 36 |
| `features.py`: records, active feature, already-moved path | 16 |
| `features.py`: refusals | 12 |
| `cli.py`: parser, dispatch, human report, exit 2 | 14 |
| **This feature alone** | **about +100** (85 to 115): 13,489 → about 13,590 |

`CORE_LINES` stays 13,500, so `test_core_line_budget` fails on this branch until #743 (15,000) merges. Philipp accepted that on 2026-10-20. T012 trims before the final proof, and T013 records the measured count.

## Rollout

- No migration. Nothing changes until someone runs `feature rename`.
- `renamed_from` is a new optional attempt field. Older dkify ignores it; `report`, `state` and `merged_head` read `feature` as before.
- Other checkouts: run the same command once after taking the commit. UPGRADING says so, and so does the command's output.
- Reversal: revert the PR. Renames already made stay valid: the records carry the new name and the folder is committed.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D-2026-10-20-rename-rewrites-structural-refs) | Rewrite only the first-line title, the `**Feature**:` value, dkify's JSON in the folder, and unquoted paths into the folder; never fixtures; list everything else by group | Keeps rocksteady's three facts (R3); `**Branch**:` stays true | Replace-all except fixtures; a per-language string parser; rewrite inside the folder only |
| 2 (D-2026-10-20-rename-carries-records) | Commit the move; carry attempts, full-gates runs, manifests and the active feature in place with `renamed_from`; refuse on open tasks and prepared swarm runs; already-moved path for other checkouts | The records are 3.8's "adoption" (R1); one writer instead of ten readers (R5); `task begin` starts clean (R2) | An alias table; leaving the move staged; refusing any feature with records |
| 3 | Code in `features.py`, the report in `cli.cmd_feature` | The feature lifecycle lives there; a script cannot carry JSONL records or call `taken_numbers` (R9) | A packaged script as in 677; a new module |
| 4 | `<new>` optional (the next free number), digits keep the slug | Renumbering after a collision is the reported case (R6) | Always require a full name |
| 5 | No `--dry-run` and no config key for fixture directories | The rename is one commit, undone by renaming back; every match is listed anyway | A preview mode; `[feature] fixtures` globs |

## Risks

- **Core budget.**
  - About +100 lines on top of a stack that is 11 lines under 13,500, so the branch fails `test_core_line_budget` until #743.
  - Mitigation: Philipp's acceptance (2026-10-20); a trim row (T012); the measured count in T013. The budget is never edited here.
- **An outside reader tailing `tasks.jsonl` by byte offset.**
  - A rename changes the file's size, although the line count stays the same.
  - Mitigation: dkify and dk-os read lines, not offsets (R5). UPGRADING names the change.
- **The quote rule is a heuristic.**
  - An unbalanced quote earlier on a line can mark a path as quoted, so it is listed, not rewritten. That is the safe direction.
  - A Markdown file with an odd number of fences above the match treats the rest of the file as quoted, which is also the safe direction.
- **Records in other checkouts** stay under the old name until that checkout runs the command. Until then, there, the old branch names no feature, and commands say "not a feature branch".
  - Mitigation: the output and UPGRADING give the command.
- **Plugins' records** (the Jev connector, the Plane plugin) keep the old name. That is out of dkify's reach, and it is stated.
- **Sibling lanes.** `UPGRADING.md` and `capabilities.toml` take appended text in 740–743 too. A conflict is resolved by keeping both sides.
