# Implementation plan: rename or renumber a feature without rewriting the history it quotes

**Feature**: `739-feature-rename`   **Spec**: `spec.md`   **Date**: 2026-10-20   **Re-scoped**: 2026-10-20, against v3.9.0 (36690320)

## Summary

v3.9 ships `dkify feature rename` (005 T009, 7446f0e5, merged in #744 at fe501ff3). It moves the folder, rewrites the feature's own Markdown, and leaves history alone. That meets the issue's first Done-when bullet for a fixture. I first planned this feature on 07e8476b as a whole command (13 rows, about +100 core lines). After merging main, I keep only what v3.9's rename leaves undone (spec § What v3.9 already does, research R11). Five code rows extend `features.rename()` in place:
1. **T015** trims the rename's own swarm scan onto `swarm.manifests`, to pay for part of what follows.
2. **T016** makes the header rule take the backticked `**Feature**:` value that dkify's templates write, and the first-line titles.
3. **T017** carries each task's latest attempt to the new name, appended with `renamed_from`. It points the active feature at the new name when the branch is the old one, and keeps the attempt count. A second checkout catches up by running the same command.
4. **T018** lists every match the rename left, by group, and prints the commit of the staged move and the branch commands.
5. **T019** renumbers by number, and refuses a number another branch holds.

T014 rewrites the three acceptance files first, as red-first tests against v3.9's rename. T011 records the change, T012 trims, and T013 proves it.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | none new. v3.9's `features.rename` (`features.py:150-208`), `features.taken_numbers` (`:100-133`), `paths.current_branch` (`paths.py:122`), `paths.git` (`paths.py:92-98`, `ok=(0, 1)` for `git grep`), `runlog.latest_by_task` and `record_attempt` (`runlog.py:110-135`), `swarm.manifests` (`swarm.py:120-130`), `report.attempt_lines` (`report.py:234-247`), `taskrun._record` (`taskrun.py:576-579`) |
| Storage | no new file. Appended lines in `.dk/runs/tasks.jsonl`; `active-feature`; `renamed_from` added to `dk.task-attempt.v1` (data-model.md) |
| Testing | `uv run pytest`. Black-box acceptance tests run the `dkify` binary in temp repos (`tests/acceptance/test_feature_rename_cli.py`, `test_feature_rename_records.py`, helpers from `test_task_loop.py`). v3.9's unit tests (`tests/unit/test_feature_rename.py`) are extended, not replaced |
| Target platform | the `dkify` CLI on macOS and Linux |
| Performance goals | one more `git grep` per rename; `taken_numbers` (up to 7 git calls, #704) only when the number changes. Not on any hook path |
| Constraints | **`CORE_LINES = 15100`, with 15,075 used at 36690320: 25 lines for 739–743 and #792 together** (§ Core budget). Exit codes as v3.9's rename uses them (refusals exit 1). Writes are temp then `os.replace`, or append through `runlog.record_attempt`. `features.py`'s top level stays light: the plan gate imports it (`hooks.py`), so it gains only the three compiled group patterns |

## Principles check

- **1. Plan before code**: this plan, re-scoped before any task begins on the new base. T006's attempts on the old base are forgotten (§ Decisions).
- **2. Verify before done**: T014 writes every red test before any code row, with `xfail(strict=True, raises=AssertionError)`, and records the red run. Each code row removes exactly its markers. How each check is shown to catch:
  - the issue's three quoted facts are planted, and the unmarked find-and-replace control shows they catch a replace-all;
  - a `blocked` and an `awaiting_merge` attempt are planted, so v3.9's rename turns them `runnable` today (red);
  - a spec on a pushed branch takes the target number.
- **3. Small, reviewable changes**: 9 open rows, one concern each, one PR. The code rows run in order because they share `features.py`.
- **4. Say what you could not do**: the core cost is stated per row and does not fit by itself (§ Core budget). Plugins keep their records under the old name. Whether the rename should commit is left to Nick (§ For Nick).
- **5. Leave the tree clean**: the rename stages the move as v3.9 does, and prints the exact commit. The refusal changes nothing (SC-004).
- **Active tags**: none in this repo. Its rules are its tests: the budgets, the capability ledger and the skill lint.
- **AGENTS.md**:
  - attempts are recorded only through `runlog.record_attempt`;
  - `renamed_from` is an added field, and none is renamed;
  - `emit.result` and `--json`;
  - no new config key;
  - `git grep` is a read through `paths.git`.

## Project structure

```
src/dkify/features.py   module level beside FEATURE_DIR (:12): the fixtures/tests/docs patterns (T018)
                        rename() (:150-208): manifest scan on swarm.manifests, glob/json imports gone (T015);
                        backticked **Feature**: and first-line titles (T016); the already-moved path, _carry() after
                        the move, the active feature from the branch (T017); git grep, matches, branch, commands (T018);
                        digits keep the slug, a taken number is refused with the next free (T019)
                        _carry(project, old, new) -> int after rename() (T017)
src/dkify/cli.py        cmd_feature's rename branch (:120-121): the groups, the branch line, the three commands (T018)
src/dkify/taskrun.py    _record (:577): prior = the highest attempt number of the task, not the count of its lines (T017)
src/dkify/report.py     attempt_lines (:234-247): a line with renamed_from is not an attempt (T017)
tests/acceptance/test_feature_rename_cli.py      realigned (T014): quoted history stays, headers, matches, branch
                        and commands, a number keeps the slug, a taken number is refused; the control kept
tests/acceptance/test_feature_rename_records.py  realigned (T014): verify under the new name, held and awaiting
                        merge survive, history stays, a second checkout
tests/acceptance/test_feature_rename_refusals.py deleted (T014): its cases are v3.9's, or moot without a commit
tests/unit/test_feature_rename.py  v3.9's; the feat fixture gains the backticked header and a title (T016)
tests/fixtures/task-attempt.v1.json, tests/unit/test_runlog.py   + renamed_from (T017)
UPGRADING.md, capabilities.toml   one bullet; [feature-numbers-and-rename] gains the new tests (T011)
.dk/specs/739-feature-rename/research/   red-first-v39.md, trim-pass.md, local-proof.md (evidence)
```

## Design

### Components

- **The trim (T015)**: `rename()` scans `.dk/runs/*/swarm.json` with its own loop (`features.py:172-178`). `swarm.manifests(project)` already does it (`swarm.py:120-130`). One `next(…)` over it keeps the same condition and message, and the `glob` and `json` imports go. `swarm.manifests` skips files that are not JSON, as the loop did. It does not catch `OSError` on a manifest that vanishes mid-read, and the loop did; dkify writes manifests atomically, so I accept that.
- **Headers (T016)**: two regular expressions in the existing loop. `^(\*\*Feature\*\*:\s*\`?)<old>\b` replaces v3.9's `^(\*\*Feature\*\*:\s*)<old>\b`. `\A(#[^\n]*?)<old>\b` rewrites a first-line title. `**Branch**:` is never touched, because that branch really is still the old one.
- **Records (T017, data-model.md)**:
  - `_carry(project, old, new)` reads `runlog.latest_by_task(project, old)` and `latest_by_task(project, new)`. For each task with no attempt under `new`, it appends the old latest line with `feature` = `new` and `renamed_from` = `old` through `runlog.record_attempt`, and returns the count.
  - Nothing is rewritten, so v3.9's "append-only history" holds, and a line appended by another process at the same moment is never lost.
  - `state.fold` reads the latest line per task (`state.py:134-199`), so held and awaiting-merge states follow.
  - `taskrun._record` numbers the next attempt from the highest recorded `attempt` of the task under the feature, so the count follows too. On a log without renames, the highest number equals the count.
  - `report.attempt_lines` skips a carried line, so `report review`, the first-pass rate and `usage` never count it.
  - The active feature moves when it was `<old>` (v3.9) or the branch is `<old>`. Without that, every command on the old branch stops with "not a feature branch".
  - The already-moved path runs before `resolve`, which would fail on a missing folder. With no `.dk/specs/<old>/` and an existing `.dk/specs/<new>/`, given as full names, it carries the records, points the active feature, and returns `moved: false`.
- **Matches and commands (T018)**:
  - after the rewrites, one `git grep -n -I -i -F --untracked -e <old> -e "feature <NNN>"`. Exit 1 means no match (`ok=(0, 1)`);
  - each hit is `path:line:text`, split on the first two colons. Its group is the first of fixtures, tests or docs whose pattern matches its path, else code;
  - the result gains `matches` (four keys, always present), `branch` and `commands`. The commands are the commit of the staged move, `git commit -m "docs(<new>): rename feature <old> to <new>" -- .dk/specs/<old> .dk/specs/<new>`, then `git switch -c <new>` and `git push -u origin <new>`;
  - `cmd_feature` prints the groups that have hits, then the branch line and the commands (contracts/cli.md).
- **Numbers (T019)**:
  - digits-only `<new>` becomes `f"{int(new):03d}-{slug}"` before v3.9's slug rule;
  - when the number differs from `<old>`'s and `taken_numbers` holds it, `FeatureError` names the next free number, computed as `create()` computes it (`features.py:127`).

### Data model

`data-model.md`: the carried line, what stays history, and the result's new keys.

### Interfaces

`contracts/cli.md`: v3.9's usage, the new output lines, the JSON result's new keys, the refusal and the already-moved line.

### Error handling

- **`<old>` unknown or ambiguous**: v3.9's `resolve` error, exit 1, listing the features. That is the example's state after the merge, where both `003-…` folders exist; the full name works.
- **A taken number**: `FeatureError`, exit 1, before anything moves.
- **`git grep` fails** (not exit 0 or 1, or git missing): `paths.git` returns `None`, and the four groups stay empty. The move has already happened by then, so the rename does not fail on its report.
- **The already-moved path in a checkout that already carried**: `_carry` skips every task that has an attempt under the new name, so a re-run appends nothing and reports 0.

## Testing strategy

| Test (file) | Proves | Red on fe07f95e because |
|---|---|---|
| `test_quoted_history_stays` (cli, unmarked) | Done-when 1, FR-004 | **green on v3.9 by design**: it pins v3.9's behaviour on the issue's three facts |
| `test_a_find_and_replace_would_break_these` (cli, the control, unmarked) | the planted facts catch a replace-all | green by design |
| `test_headers_follow_in_the_template_form` (cli) | US1-1, FR-003(a) | v3.9's rule misses the backtick and the titles (`AssertionError` on the header line) |
| `test_every_other_match_is_listed_by_group` (cli) | Done-when 2, US2, FR-005, SC-001 | nothing is listed: the expected `path:line:` lines are absent |
| `test_branch_is_left_alone_and_the_commands_are_printed` (cli) | US4, FR-010 | no `commands` in the result (asserted present before use) |
| `test_a_number_keeps_the_slug` (cli) | US1-2, FR-001 | v3.9 makes `003-004` |
| `test_a_taken_number_is_refused_naming_the_next_free` (cli) | US5, FR-011, SC-004 | v3.9 moves into the taken number (exit 0, not 1) |
| `test_done_when_task_verify_works_under_the_new_name` (records) | Done-when 3, US3-1, US3-3, SC-002 | `dkify tasks` without `--feature` exits 1 on the old branch |
| `test_held_and_awaiting_merge_survive_and_history_stays` (records) | US3-2, US3-4, FR-006, FR-007, SC-003 | T003 and T004 show `runnable` |
| `test_a_second_checkout_moves_only_its_records` (records) | US3-5, FR-009 | v3.9's `resolve` fails on the missing folder (exit 1) |
| `tests/unit/test_feature_rename.py` (v3.9's, extended in T016) | v3.9's rules stay, plus the template header | the extension is written with T016's code |
| `test_fixture_pins_the_field_names` (existing, + `renamed_from`) | data-model | extended with T017's code |
| `test_core_line_budget` (existing) | SC-006 | must stay green: § Core budget |

**Gate**: the repo's one gate, `pytest` in `.dk/config.toml` (`-n auto -m "not timing"`). Planning runs no gate. The merge of main makes `dkify tasks` print NOT VERIFIED (#708) until a green `dkify gates run` on this head. T013 is that run, and `stage close` needs it (`stage.py:317`).

## Core budget

`test_core_line_budget` counts the non-blank lines of `src/dkify/**/*.py`. At 36690320 that is **15,075 of `CORE_LINES = 15100`**. The 25 free lines are shared by 739–743 and Nick's #792. The owner ruling D-20261018-core-budget-15000 says: over budget means trim, not raise.

| Row | Change | Non-blank lines |
|---|---|---|
| T015 | `rename()`'s swarm scan on `swarm.manifests`; `glob`, `json` imports gone | **−7** |
| T016 | backticked `**Feature**:` (changed in place), first-line title (one line) | **+1** |
| T017 | `_carry` (7), the already-moved path (3), the active feature from the branch (changed in place), `prior` (changed in place), `attempt_lines` (+1) | **+11** |
| T018 | three group patterns (3), `git grep` and grouping (4), result keys (2), the CLI's report (3) | **+12** |
| T019 | digits keep the slug (2), the taken-number refusal with the next free (3) | **+5** |
| **This feature** | | **about +22** (17 to 27): 15,075 → about 15,097 |

The rule, for the build:
- every code row measures the count before it starts, and writes the measured count into its commit message;
- **the build stops before any row whose estimate would push `test_core_line_budget` over `CORE_LINES`, and reports**;
- no row edits `tests/acceptance/test_budgets.py`, and nothing in this feature raises `CORE_LINES`. Room comes from the stack's plan: trims, or an ask that Philipp approves before it goes to Nick;
- the rows are in priority order. If the stack's budget leaves room for only part of this feature, the build stops at the first row that does not fit:
  - T015 frees room;
  - T016 and T017 are P1 correctness;
  - T018 is Done-when 2;
  - T019 is P1 for collisions, and the cheapest to defer.

This feature alone fits only if no other feature of the stack lands first. That is the stack's decision, not this feature's.

## Rollout

- No migration. Nothing changes until someone runs `feature rename`.
- `renamed_from` is a new optional attempt field. Older dkify ignores it. An older `report` counts a carried line as one more attempt, which is the only visible difference.
- Other checkouts run the same command once after taking the commit. UPGRADING says so, and so does the already-moved line.
- Reversal: revert the PR. Carried lines stay, and are harmless: they repeat each task's latest state under the new name.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D-20261020-rename-lists-matches) | Keep v3.9's rewrite rule: the folder's own Markdown only, with the move staged. Add the template's backticked header and first-line titles. List every other match by group, and print the commit command | v3.9 shipped it, and it never rewrites history. The issue's second Done-when bullet asks for the list, not more rewrites | My first plan's quote-and-fence rule rewriting paths repo-wide (+60 lines); committing inside `rename` (changes v3.9's tested contract, `test_a_bare_slug_keeps_the_number_and_git_tracks_the_move`) |
| 2 (D-20261020-rename-carries-latest-attempts) | Append each task's latest attempt under the new name with `renamed_from`; the attempt number from the highest recorded; `report` skips carried lines; the already-moved path for other checkouts | Keeps v3.9's append-only `tasks.jsonl`. Fixes the fail-open I reproduced (research R11) with one writer and two one-line reader changes | Rewrite in place (my first plan; breaks append-only, needs the size re-check); copy every old line (doubles history, miscounts `report`); an alias table read by every reader |
| 3 | Forget T006. Its three attempts on the old base stay in the log and in `refs/dkify/attempts/` | v3.9's `features.rename` replaced what it was to build | Re-begin it on the new base (it would rebuild v3.9's code) |
| 4 | Refusals exit 1, as v3.9's do | One convention per command | Exit 2 for refusals (my first plan) |

The two decisions of my first plan, D-2026-10-20-rename-rewrites-structural-refs and D-2026-10-20-rename-carries-records, were files under `.dk/memory/decisions/` on this branch only. They are superseded by decisions 1 and 2. v3.9 keeps decisions in `.dk/memory/decisions.md` (005 T019, da1cacec), so the two live ones are entries there.

## For Nick

- **Should `rename` commit the move itself?** I kept your staged move. But a `task verify` before the person commits it splits the rename across two commits. I reproduced this on fe07f95e: the task's commit held the new `tasks.md` while the old one's deletion stayed staged, so HEAD carried both folders' `tasks.md`. My rows print the exact commit command. A commit inside `rename` would cost about 3 lines and change `test_a_bare_slug_keeps_the_number_and_git_tracks_the_move`. Needs your decision.

## Risks

- **Core budget.** About +22 on a budget with 25 free for the whole stack (§ Core budget). Mitigation: T015's trim, T012's trim pass, the measured count per row, and the stop rule.
- **A carried line is a copy.** `nudge` reads `tasks.jsonl` directly (`nudge.py:92`). Under the new name it sees the carried failure as the task's latest failure, which is true.
- **`git grep -F` lists a longer name that starts with the old one** (`003-x-extra`). It is listed, never rewritten: the safe direction.
- **Records in other checkouts** stay under the old name until that checkout runs the command. Until then, there, the old branch names no feature. Mitigation: the already-moved line and UPGRADING.
- **Plugins' records** (the Jev connector, the Plane plugin) keep the old name. That is outside dkify's reach, and it is stated.
- **Sibling lanes.** 740–743 and #748 append to `UPGRADING.md` and `capabilities.toml`. A conflict is resolved by keeping both sides.
