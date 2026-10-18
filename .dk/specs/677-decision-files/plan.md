# Implementation plan: decisions that two branches can each add and merge without a conflict or a renumber

**Feature**: `677-decision-files`   **Spec**: `spec.md`   **Date**: 2026-10-18

## Summary

Each decision becomes a new file, `.dk/memory/decisions/<yyyy-mm-dd>-<slug>.md`, with the id `D-<yyyy-mm-dd>-<slug>`. It is written by a new core command, `dkify decisions new`. Two branches that each add one therefore add different files, which git merges with nothing to resolve (research R1, spike E2).

`dkify decisions list` and `dkify decisions show` compute the index from the files every time they run. They read the old numbered `.dk/memory/decisions.md` too, which no command migrates or rewrites, so `D014` still resolves. Nothing generated is committed, so the index can never conflict.

Lessons stay one curated file. A dkify-owned block in `.gitattributes`, identical on every branch, gives `.dk/memory/lessons.md` git's union merge driver. The numbered decisions file is deliberately kept out of that block, because union merges two different D015 entries into a silent duplicate (R4, spike E6).

The four command bodies that record decisions switch to the new command. The core cost, about +95 lines (R2), does not fit the budget. Every core row therefore waits on the owner's ruling (T008), and the feature never edits `CORE_LINES` itself.

## Ruling of 2026-10-18 (DKOSPLAT-122, D022)

The coordinator took research R3's fallback instead of the +95-line core design: the command is the packaged script
`share/scripts/decisions.sh`, so `src/dkify` gains only the `.gitattributes` block (about +8 lines) and `CORE_LINES` is not raised.
This replaces, wherever they differ below: `src/dkify/decisions.py` and the `cli.py` edit (not written), the Codex allow rule
(rows T007 and T010 are dropped, FR-014 is not met), and the lint's CLI-map entry (not added). T008 now records the ruling instead of holding.
`contracts/decisions-cli.md` lists the script's differences from the contract text.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (dkify runs on 3.14) |
| Primary dependencies | none new; `emit`, `paths`, `features.slugify`, `context.replace_block`, `scaffold.Transaction` |
| Storage | files in the project: `.dk/memory/decisions/*.md` (new), `.dk/memory/decisions.md` (read only), `.gitattributes` (block) |
| Testing | pytest: `tests/acceptance/` black-box (the `dkify` binary in temporary repositories, `DKIFY_HOME` temporary), `tests/unit/` |
| Target platform | the `dkify` CLI; agent skill bodies (Claude, Codex, OMP) |
| Performance goals | startup budget unchanged (top-level imports stdlib and dkify only); `list` reads one file plus one directory |
| Constraints | `CORE_LINES = 13500` (`tests/acceptance/test_budgets.py:16`); command bodies ≤ 9 KiB with no narration (`tests/unit/test_skill_lint.py:16`, `:52`); commands register themselves with `--help` text; writes are temp-then-`os.replace` |

No `NEEDS RESEARCH` remains. R1–R8 in `research.md` resolve the index location, the cost, the fallback, union behaviour, collisions, the interaction with open branches and #712, the 3.x prior art and #704.

## Principles check

- **Plan before code.** This plan, and `tasks.md` with every file declared.
- **Verify before done.**
  - Every behaviour change gets a red-first row. Its tests are committed as `xfail(strict=True)` and recorded red with `--runxfail` against unchanged code.
  - The code row that `[needs:]` it removes the marker. A strict xfail that passes early fails the gate, so the gate itself proves each test was red before its change.
  - Each new check also gets a planted violation and a control.
- **Small, reviewable changes.** 16 rows; the command, the `.gitattributes` block and the bodies land in separate rows.
- **Say what you could not do.** The budget is not ours to raise: T008 is a held operator sign-off, and the core rows depend on it. Rows that only the owner can unblock are held, not skipped.
- **Leave the tree clean.**
  - No migration and no generated file in git.
  - dkify's own `.gitattributes` render is committed (dogfood test).
  - The only edit to dkify's numbered file is its header line 3, which no open branch touches (R6, E8).
- **Tags.** None are active in this repository (`check.require_tags = false`). Its rules are its tests: the core line budget, the capability ledger (`tests/test_capabilities.py`), the skill lint and the dogfood test. This plan keeps each of them green and extends the skill lint and the dogfood test.
- **Repository conventions (AGENTS.md).**
  - Commands register through `cli.COMMAND_MODULES`.
  - `emit.event` / `result` / `warn`, and `--json`.
  - Templates resolve through `paths.resolve`, never `share/` directly.
  - Exit codes: 0 ok, 1 finding, 2 usage or precondition.
  - Writes are temp then replace.
  - No new config key, so `config.defaults.toml` is untouched.

## Project structure

```
src/dkify/decisions.py                     NEW   `dkify decisions new|list|show` (contracts/decisions-cli.md), ≈ 85–90 lines
src/dkify/cli.py                           EDIT  COMMAND_MODULES (cli.py:148–164): add "decisions"
src/dkify/context.py                       EDIT  the union lines and `gitattributes(existing)` beside `gitignore()` (context.py:93–94); markers SH_START/SH_END (context.py:14)
src/dkify/scaffold.py                      EDIT  `_sync`: `merged(".gitattributes", context.gitattributes(…))` after the .gitignore write (scaffold.py:541), inside the same step
src/dkify/taskrun.py                       EDIT  SYNC_MANAGED (taskrun.py:47–49): add ".gitattributes"
src/dkify/share/templates/decision.md      NEW   the decision file template (heading with <id> — <title> (<date>), Decision/Why/Consequences)
src/dkify/share/memory/decisions.md        DELETE  new projects get no numbered file (init seeds share/memory/*.md: scaffold.py:301–303)
src/dkify/share/hooks/codex-dkify.rules    EDIT  allow `dkify decisions list` and `dkify decisions show` (after line 9)
src/dkify/share/commands/dk-plan.md        EDIT  :13 (read: decisions list/show), :30 (record: decisions new, cite by id), :46 (Output: <ids>)
src/dkify/share/commands/dk-constitution.md EDIT :13, :44, :58 (PR #712 edits :42 only; merges cleanly, research R6 E5)
src/dkify/share/commands/dk-stage.md       EDIT  :43 (record with decisions new; commit .dk/memory/decisions/ with the close)
src/dkify/share/commands/dk-build.md       EDIT  :47 (record any new decision with decisions new)
src/dkify/share/templates/stage-status.md  EDIT  :62 "New decisions by stage" gets a one-line comment: the ids decisions new printed
.gitattributes                             NEW   dkify's own render of the block (dogfood)
.dk/memory/decisions.md                    EDIT  header line 3 only: where new decisions live and how D### still resolves (no entry touched)
tests/acceptance/test_decision_files.py    NEW   black-box: new/list/show, every refusal and problem (planted + control), SC-001 and SC-002 merges
tests/acceptance/test_init_sync.py         EDIT  the .gitattributes block (init, kept lines, project pattern wins, symlink refused, sync --check drift), lessons union merge vs decisions.md conflict, no numbered seed; :312 drops "decisions.md"
tests/acceptance/test_task_loop.py         EDIT  an undeclared .gitattributes change is not absorbed; a declared one is committed (beside :475–485)
tests/acceptance/test_dogfood.py           EDIT  BLOCKS (:21–25) gains .gitattributes
tests/unit/test_skill_lint.py              EDIT  CLI (:19–41) gains decisions; KNOWN_DK_PREFIXES (:50) gains .dk/memory/decisions/; a lint against "next D-number" and appends to decisions.md, planted in test_lint_catches_what_it_claims (:129)
tests/unit/test_codex_guards.py            EDIT  decisions list/show allowed, decisions new not (beside :140–146)
capabilities.toml                          EDIT  new row [decision-files] after [memory] (:290–297), away from #712's [memory-hygiene] edit (:449)
UPGRADING.md                               EDIT  one bullet in "What changed in 3.5, in one screen" after the task-log bullet (:143)
.dk/specs/677-decision-files/verification/ NEW   red runs per test row, the budget record, the final evidence
```

## Design

### Components

- **`decisions.py`** implements the record grammar, `entries(project) -> (records, problems)`, the id matcher and the three actions (contracts/decisions-cli.md).
  - It depends on `emit`, `paths.require_project` and `paths.resolve` (for the template), and on `features.slugify` (`features.py:92`).
  - It never calls `features.taken_numbers` (`features.py:100`) or any git command (R8).
- **The `.gitattributes` block.**
  - `context.gitattributes(existing: str) -> str` builds the block: the union line for every pattern that the project's lines outside the block do not already set.
  - It wraps the block with `replace_block(existing, …, SH_START, SH_END)` (`context.py:25`).
  - `scaffold._sync` writes it through `merged()` (`scaffold.py:465`), right after `.gitignore` (`scaffold.py:541`).
  - The step label `.env.example and .gitignore` is kept: `tests/acceptance/test_init_sync.py:176` pins it.
- **`taskrun.SYNC_MANAGED`** (`taskrun.py:47`) gains `.gitattributes`. `is_sync_managed` (`taskrun.py:92`) then keeps a background sync's rewrite out of an open task (`taskrun.py:341`), as it already does for `.gitignore`.
- **The seed.**
  - Deleting `share/memory/decisions.md` stops `init` from writing a numbered file. `scaffold.py:301–303` copies whatever `share/memory/*.md` holds.
  - `setup` stages a fresh central share and removes the old one (`scaffold.py:135–143`), so no stale copy survives.
  - Existing projects keep theirs: `sync` never touches `.dk/memory/`, and `adopt` keeps it (`adopt.py:315`).
- **The command bodies.** They switch from "append with the next D-number" to `dkify decisions new`, and from reading the file to `dkify decisions list`/`show`.
- **The skill lint.** It learns the `decisions` subcommands and the `.dk/memory/decisions/` path, and it fails any body that says "next D-number" or tells an agent to append to `.dk/memory/decisions.md`.

### Data model

Two record shapes, one id space (contracts/decisions-cli.md, "The record"):

- **The decision file** `.dk/memory/decisions/<yyyy-mm-dd>-<slug>.md`, id `D-<date>-<slug>`. It is immutable by convention: a later decision supersedes it, never an edit.
- **The numbered entry**, `## D### — title (date)` in `.dk/memory/decisions.md`. Read only.
- **The listing** is computed per call, never stored. A problem is one of three things: a misnamed file, a heading that disagrees with its id, or an id used twice.

### Interfaces

- `dkify decisions new|list|show`: contracts/decisions-cli.md.
- `.gitattributes` block: contracts/gitattributes-block.md.
- The command-body wording: contracts/decisions-cli.md, "What the skill bodies say".

### Error handling

| Failure (spec edge case) | Handling |
|---|---|
| Same date and slug in this checkout | `new` exits 2 naming the file; nothing written |
| Same date and slug on two branches | git add/add conflict at merge (R5, E3), the visible signal; the second branch renames its file and citations |
| Title with no slug characters, or a bad `--date` | `new` exits 2 asking for `--slug` or `yyyy-mm-dd` |
| No numbered file and no decisions directory | `list` says "no decisions yet", exit 0; `show` exits 1 |
| A numbered heading with no date | listed with `date: null`; still resolves |
| A misnamed file, a heading/id mismatch, a reused number | `list` exits 1 naming each; `show` of a reused number exits 1 naming both lines |
| A 3.x `.gitattributes` without a block | its lines are kept; the block is appended |
| The project sets the lessons pattern itself | the block leaves the pattern out |
| A symlinked `.gitattributes` | `merged()` refuses with the #430 warning; counted as refused |
| A background sync rewrites `.gitattributes` during a task | not the task's work unless it is declared (`SYNC_MANAGED`) |
| A lesson removed beside another branch's append | the union driver brings it back (R4, E4b); UPGRADING says so |

## Testing strategy

Gate: the repository's single pytest gate (`[gates.extra] pytest`, `uv run pytest -n auto -m "not timing" -x`). On this shared machine, rows run it at two workers (`PYTEST_XDIST_AUTO_NUM_WORKERS=2 dkify task verify <T>`).

**Red first, enforced by the gate.**
- Each test row (T002–T007) commits its tests marked `@pytest.mark.xfail(strict=True, reason="red until T0nn: …")`.
- It runs them once with `uv run pytest --runxfail <node ids>` against the unchanged code, and writes the failure lines to `verification/<T>-red.md`. Every row is expected red at `f6212585` for the reason listed below.
- The gate passes while each test fails, and it fails if a test passes before its code row ("XPASS(strict)").
- Only a test that fails on the unchanged code carries the marker. A control that already passes is committed unmarked: the numbered-decision conflict in SC-003, the declared `.gitattributes` commit, and the planted lint string.
- The code row removes the markers and makes them pass.

| Test (file) | Proves | Red at `f6212585` because | Code row |
|---|---|---|---|
| `test_decision_files.py::test_new_*`, `::test_list_*`, `::test_show_*` | FR-001, FR-002, FR-003, FR-005, FR-006, FR-007, FR-008; US4 planted problems, each with a control | `dkify decisions` is an unknown command (argparse exit 2) | T009 |
| `test_decision_files.py::test_two_branches_each_add_a_decision_and_merge_cleanly` | SC-001 / Done-when 1: the command `/dk-plan` prescribes, run on two branches, then `git merge` exits 0, no `U` paths, both ids unchanged | same | T009 |
| `test_decision_files.py::test_an_old_number_still_resolves` | SC-002 / Done-when 2: a copy of dkify's real `decisions.md`; `show D014` and `show d14` print line 75's entry; `list` shows D001–D014 and the new records | same | T009 |
| `test_decision_files.py::test_dkifys_own_decisions_list_cleanly` | `decisions list` over this repository's own `.dk/memory` exits 0 (no reused number after the reserved D015–D026 land) | same | T009 |
| `test_init_sync.py::test_init_writes_the_merge_attributes_block` … `::test_sync_check_reports_a_stale_merge_attributes_block` | FR-010, FR-011: block content, kept lines, project pattern wins, symlink refused, `--check` exit 1 on a missing or stale block (planted) and 0 after sync (control) | no `.gitattributes` is written | T011 |
| `test_init_sync.py::test_lessons_merge_and_numbered_decisions_still_conflict` | SC-003, FR-012: after init and a commit, two lesson appends merge (exit 0, both kept); two numbered appends conflict | the lessons merge conflicts | T011 |
| `test_init_sync.py::test_a_new_project_gets_no_numbered_decisions_file` | FR-009 (seed) | init seeds `decisions.md` | T012 |
| `test_task_loop.py::test_undeclared_gitattributes_change_is_not_absorbed_by_an_open_task`, `::test_declared_gitattributes_is_committed` | FR-013 | `.gitattributes` is not sync-managed, so the undeclared change lands in T001's commit | T011 |
| `test_dogfood.py` with `.gitattributes` in `BLOCKS` (parameter marked xfail strict) | FR-011: dkify's own tree commits its render; a copy without the block is drift (planted) | the repository has no `.gitattributes` | T012 |
| `test_skill_lint.py::test_no_body_numbers_decisions_by_hand`, plus a planted case in `test_lint_catches_what_it_claims` | FR-004: no body says "next D-number" or appends to `.dk/memory/decisions.md` | `dk-plan.md:30`, `dk-constitution.md:44`, `dk-stage.md:43` and `dk-build.md:47` say so | T013 |
| `test_codex_guards.py::test_codex_allows_the_decision_reports` | FR-014: list and show allowed, new not | no rule | T010 |

**Unchanged suites that must stay green:**
- `test_budgets.py::test_core_line_budget`, after the ruling;
- `test_plane_plugin_home.py` (it reads D005 and D006 from the numbered file, which stays);
- `test_capabilities.py`, for the new ledger row;
- `test_init_sync.py::test_committed_file_budget` (≤ 25: `.gitattributes` in, `decisions.md` out).

FR-015 (UPGRADING) is a docs row (T014), checked by the analyze pass and the final verification (T016). It is prose, not a behaviour.

## Rollout

- **Ordering.** T008 (the owner's ruling) holds every core row: T009, T011 and their dependents. The six red-first test rows (T002–T007) and the seed removal (T012, no core lines) can land first. They change nothing that users see, and the gate stays green.
- **Existing projects.**
  - The next `dkify sync` (or `setup --sync-all`) creates or extends `.gitattributes`. The project commits it once.
  - CI's `sync --check`, where it runs, reports the file until then.
  - Existing numbered files stay, read only. The next decision an agent records is a file.
- **dkify's own repository.**
  - Branches opened before this lands keep their reserved numbered entries: D015–D016 (#712), D017–D019 (675), D020–D021 (676), D022–D024 (this planning commit) and D025–D026 (678). Nothing is renumbered.
  - Their tail-append conflicts with each other are resolved by keeping both, as today. Decisions made after this lands are files.
  - T015 adds the pointer line to the header.
- **Reversal.** Revert the PR. Decision files stay readable as plain Markdown, and the `.gitattributes` block can be deleted by hand. No data migration happens in either direction.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D022) | One file per decision, id `D-<date>-<slug>`, written by `dkify decisions new`; the index is computed by `list`/`show` and never committed | Distinct files merge cleanly (E2); a committed index would conflict like the file it replaces (R1) | Committed or gitignored index; agents writing files by hand (R2) |
| 2 (D023) | The numbered `decisions.md` stays in place, read only, resolving `D###`; never migrated; never given `merge=union`; not seeded in new projects | A migration conflicts with every open branch and rewrites quoted text; union hides a reused number (E6) | Migrate to files; union on it |
| 3 (D024) | `.dk/memory/lessons.md` gets git's union driver through a dkify-owned `.gitattributes` block written by sync, identical on every branch; a project's own line for the pattern wins | Lessons have no ids; union keeps both appends (E4a, E4d); an identical block cannot conflict (E7); 3.x's pattern rule (R7) | One file per lesson (breaks MEMHY's 200-line cap); union on feature memory (R4) |
| 4 | Same date and slug: `new` refuses in the checkout; across branches git's add/add conflict surfaces it | A suffix would hide a likely duplicate; a scan of every ref costs lines and a network call (R5) | Random or branch suffix; scan of every ref |
| 5 | Red-first through `xfail(strict=True)` committed by the test row, recorded with `--runxfail`, removed by the code row | Lets a red test land under a green gate, and the gate fails if it passes early | Uncommitted red runs (unproven); test and code in one row (no red proof) |
| 6 | Core rows wait on a held sign-off (T008); fallback = a packaged sh script (R3) | ≈ +95 lines against ≈ 40 free after #712; raising the budget is the owner's (D004) | Raising `CORE_LINES` here; squeezing `show`/`new` out of core (R2) |
| 7 | New ledger row after `[memory]`, UPGRADING bullet after the task-log bullet, no README change | Keeps this feature's hunks away from #712 and from sibling lanes' likely end-of-file appends | Appending at file ends |

## Risks

- **The budget ruling is refused or delayed.** Every core row waits. Mitigation: R3's fallback is specified. T008 records the choice, and the core rows are re-planned only if the fallback is chosen.
- **Sibling lanes touch the same files.**
  - 678 (#708) will likely edit `cli.py` (the `feature` parser, `cli.py:207`) and `test_skill_lint.py`'s CLI map (`:22`). This feature edits `COMMAND_MODULES` (`cli.py:148–164`) and adds a `decisions` line after `feedback` at the end of the map (`:40`). The hunks are separate, but the files overlap.
  - If either lane adds ledger rows or UPGRADING bullets at the end of a file, the placement above keeps this feature off those lines.
- **The union driver brings back a removed lesson** (E4b). Documented in UPGRADING. The reappearance is visible in the merge diff.
- **Agents keep appending to the numbered file from memory, out of habit.** The bodies and the lint stop the shipped text, and `list` still reads such an entry. A duplicate number shows up as a `list` problem.
- **`test_committed_file_budget` headroom.** `.gitattributes` adds one committable file and the deleted seed removes one, so the net is 0. T012 removes the seed before T011 adds the file, so the count never rises above the base, and T011 confirms it.
- **Running sync in a dkify checkout installs the shared commit-msg hook.** T011 uses the guarded two-line render (quickstart.md).
