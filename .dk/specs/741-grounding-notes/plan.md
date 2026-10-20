# Implementation plan: grounding notes, verified facts about the system as it is, trusted only while their sources are unchanged

**Feature**: `741-grounding-notes`   **Spec**: `spec.md`   **Date**: 2026-10-20

## Summary

Grounding notes are committed markdown files, `.dk/ground/<area>.md`. Each fact is a heading `## <id>: <claim>` and one or more source lines that cite paths at a commit (`contracts/note-format.md`).

One new core module, `src/dkify/ground.py`, does three things:
- it parses source lines (`cite`);
- it judges them in two git calls whatever their number (`check`): a path whose object id at HEAD differs from the cited commit's, is gone, or has an uncommitted change makes the fact stale, which is #710's `git diff --quiet <commit> HEAD -- <paths>` rule computed in one batch;
- it pins them (`pin`): a 12-hex content digest that keeps a fact checkable after a squash merge removes the commit it cites, as it does on dkify's own `main`.

`dkify ground status` shows every fact with its state before its claim, and exits 1 when any is not fresh. `dkify ground pin` writes digests. Feature 742 (#711) reuses `cite`, `check` and `pin` unchanged (`contracts/seam.md`).

`/dk-specify` and `/dk-plan` read the notes before writing or reading code, trust only fresh facts, re-verify stale ones they rely on, and write back what they learn with sources. `/dk-auto` commits the notes with the planning docs, and the brief template asks for facts to be cited as `<area>/<id>`.

The grounding cost of a planning run is measured beside 004's usage capture (D008). Core adds the agent session id to `feature.new` (two lines). Repository-only `scripts/run_usage ground` counts that session's tokens from the run's prompt to the first write of `spec.md` and appends a `ground.usage` record to the run log. Three live runs prove the saving; a person starts them (held row T014).

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | none new; git through `paths.git` (`paths.py:86-92`), the existing transcript reader (`scripts/run_usage/transcript.py`) for the measurement |
| Storage | `.dk/ground/<area>.md` (committed, `contracts/note-format.md`); `ground.usage` lines in `.dk/runs/events.jsonl` (per checkout, `data-model.md`) |
| Testing | `uv run pytest`: unit tests in `tests/unit/` on temporary git repositories, black-box tests running the `dkify` binary in `tests/acceptance/`, structure-only transcript fixtures in `tests/fixtures/ground-usage/` |
| Target platform | the `dkify` CLI on macOS and Linux; the agent command bodies (Claude, Codex, OMP) |
| Performance goals | two git calls per `ground status` or `ground pin`, none with no source lines (FR-007); 200 facts of five paths in under 0.5 s (SC-004; spike: 75 ms) |
| Constraints | `CORE_LINES = 13500` (`tests/acceptance/test_budgets.py:16`), 13,489 used at 07e8476b; command bodies ≤ 9 KiB (`tests/unit/test_skill_lint.py:16`); startup budget: module top-levels import only stdlib and dkify modules; writes temp-then-`os.replace`; exit codes per AGENTS.md |

No `NEEDS RESEARCH` remains: research.md R1–R10.

## Principles check

- **1. Plan before code**: this plan, and `tasks.md` with every file declared. Every behaviour change has a red-first test row.
- **2. Verify before done**:
  - each code row `[needs:]` its test row, whose tests are committed as `xfail(strict=True, raises=…)` and recorded red in `research/red-first.md`;
  - each new check has a planted violation that turns it red and a control that stays green (Testing strategy);
  - T013 runs the full gate once, the timing tests serially, and the quickstart by hand.
- **3. Small, reviewable changes**: 13 runnable rows, one concern each; one PR.
- **4. Say what you could not do**:
  - SC-005 needs live agent runs that spend tokens, so T014 is held for Philipp to start, with its evidence file named;
  - the core line budget is over until #743 (R9), stated per area;
  - Codex and OMP planning runs are unmeasured (spec Assumptions).
- **5. Leave the tree clean**: notes are committed files; the measurement writes only to `.dk/runs/`; `ground pin` writes atomically and leaves an unchanged file untouched.
- **Active tags**: none. This repo's rules are its tests: the core line budget, the capability ledger (`tests/test_capabilities.py`), the skill lint and the dogfood test. The plan extends the skill lint and the ledger and keeps the rest green, except the core line budget, which Philipp accepted failing until #743.
- **AGENTS.md**:
  - the command registers through `cli.COMMAND_MODULES` with `--help` text on every argument;
  - `emit.result` for both answers, `emit.event("ground.pin", …)` for each file pin changes, `emit.warn` for an ignored file; `--json` works;
  - git only through `paths.git`; no child process otherwise;
  - writes temp-then-`os.replace`;
  - no new config key, so `config.defaults.toml` is untouched;
  - exit codes 0, 1, 2, 3 as AGENTS.md defines them.

## Project structure

```
src/dkify/ground.py                         (new) FACT, CITE; cite(), facts(), check(), _digest(), pin() — the seam
                                            (contracts/seam.md); status(), cmd_ground(), register() — the command
                                            (contracts/cli.md)
src/dkify/cli.py                            COMMAND_MODULES (cli.py:148-164): "ground"
src/dkify/features.py                       import os (features.py:6); feature.new event (features.py:152-153):
                                            agent_session_id=os.environ.get("CLAUDE_CODE_SESSION_ID") or None
src/dkify/share/templates/ground.md         (new) the note template: the format, the states, an example fact of each label,
                                            and the external-fact limit
src/dkify/share/commands/dk-specify.md      a new step between step 3 (feature new, dk-specify.md:15-19) and step 4
                                            (write the spec, :20): read, trust, re-verify, write back, pin
src/dkify/share/commands/dk-plan.md         step 3 (dk-plan.md:15-19): read the notes before the code; write back what
                                            the plan learned about existing behaviour, with sources, then pin
src/dkify/share/commands/dk-auto.md         step 1 (dk-auto.md:42): cited facts read through `dkify --json ground status`;
                                            step 6 (:47): adds `.dk/ground/` (`.dk/memory/decisions/` comes from #749's fix, aafc3d25)
src/dkify/share/templates/intent.md         "What each section becomes" (intent.md:16-17) and "Current state (verified)"
                                            (:37-39): cite `<area>/<id>` facts instead of restating them
src/dkify/share/hooks/codex-dkify.rules     after line 9: the read-only allow rule for `dkify ground status`
scripts/run_usage/ground.py                 (new) the grounding-cost measurement (contracts/cli.md, data-model.md)
scripts/run_usage/__main__.py               the `ground` subcommand: parser (__main__.py:28-53), dispatch (:56-74)
tests/unit/test_ground.py                   (new) cite, facts, check rule table, squash merge, git-call count, pin, no git,
                                            the timing test
tests/acceptance/test_ground.py             (new) black-box status and pin, exit codes, output, plan-gate and task-verify
                                            controls, feature.new's session id
tests/unit/test_skill_lint.py               CLI map (test_skill_lint.py:19-41) gains "ground": {"status", "pin"};
                                            KNOWN_DK_PREFIXES (:50) gains ".dk/ground/"; the guidance lint and its planted case
tests/unit/test_codex_guards.py             a new test beside test_codex_gets_the_read_only_allow_rules (:140-146):
                                            `ground status` allowed, `ground pin` not
tests/unit/test_run_usage_ground.py         (new) the window, subagents, a shell write, the unmeasured reasons, once per
                                            feature, the canary
tests/fixtures/ground-usage/                (new) structure-only transcripts (main and subagent), an events.jsonl,
                                            expected.json, README.md
capabilities.toml                           (new row [grounding-notes] after [decision-files], capabilities.toml:304-319)
UPGRADING.md                                one bullet under "What changed in 3.5, in one screen" (UPGRADING.md:137-145)
.dk/specs/741-grounding-notes/research/     baseline.md, red-first.md, trim-pass.md, local-proof.md,
                                            grounding-cost-proof.md (T014, held)
```

## Design

### Components

- **`ground.cite(line)`**: `CITE.match`; splits the backticked paths, strips `#symbol` into `symbols`, refuses a path starting with `/` or holding a `..` segment. Returns the dict, the reason string for a malformed line, or None (`contracts/seam.md`).
- **`ground.facts(text)`** (private to the command, not part of the seam): walks the lines; a `FACT` heading opens a fact; `cite()` collects its source lines; a malformed line, a duplicate id, or no source line marks the fact. About 15 lines, as in the spike's `parse`.
- **`ground.check(project, cites)`**: builds the batch (each distinct commit, `<commit>:<path>`, `HEAD:<path>`), runs `cat-file --batch-check` once and `--no-optional-locks status --porcelain -z --untracked-files=all` once, then applies the state table (`contracts/note-format.md`). A cited directory matches status entries under it by prefix.
- **`ground._digest(ids, rev, paths)`**: SHA-1 over the sorted `<path> <id>` lines, first 12 hex.
- **`ground.pin(project, files)`**: parses each file's lines with `cite()`, asks one batch for the commits and `<commit>:<path>` ids, inserts ` (digest …)` after the commit on every line it can pin, writes changed files temp-then-replace.
- **`ground.status(project, areas)`** and **`cmd_ground`**: list `.dk/ground/*.md` (warning for any other name), resolve named areas (exit 2), parse, call `check` once for every source line of every fact, fold line states into fact states (worst first), print per `contracts/cli.md`, return 0, 1 or 3. `pin` reuses the same file listing.
- **`register(sub)`**: `ground` with `action` in `{status, pin}` and `areas` (`nargs="*"`), each with `--help` text.
- **`features.create`**: one keyword on the existing `emit.event` call.
- **`scripts/run_usage/ground.py`**: `measure(project, feature, root)`:
  - the newest `feature.new` event for the feature (`runlog.read_jsonl` of `events.jsonl`);
  - the session's files (`transcript.session_files`);
  - window start, the last `type: user` line with string content (or a text block and no `tool_result`) in the main file before the end of the second the event was recorded in (`feature.new`'s `ts` has whole seconds; transcript times have milliseconds);
  - window end, the first tool call, main file or subagent file, that writes `.dk/specs/<feature>/spec.md`: `Write`/`Edit`/`MultiEdit` by `input.file_path`, or a shell call by `dkify.hooks.shell_targets()` over the text `transcript._shell_commands()` yields. A small scan of `tool_use` blocks of its own, because `transcript.tool_calls()` keeps paths only for read tools;
  - the sum of `transcript.usage()` over the main file (`main=True`) and each subagent file (`main=False`) in the window, a bucket null when any part is null.

  `ground(project, feature, recompute)` appends the record through `emit.event("ground.usage", …)`, once per feature unless `--recompute`.
- **The guidance**: the four bodies and the template, worded in `tasks.md` T008 and checked by the lint T007.

### Data model

`data-model.md`: the area note, the fact, the source line and its state tree, the `ground.usage` record, and the `feature.new` field.

### Interfaces

- `contracts/note-format.md`: the file format, the regular expressions, the state table and its reason texts.
- `contracts/cli.md`: `dkify ground status`, `dkify ground pin`, the changed `feature.new` event, `run_usage ground`, and the Codex rule.
- `contracts/seam.md`: `cite`, `check` and `pin`, the API feature 742 reuses.

### Error handling

- **No git, or git fails**: every line `unknown` (`git could not be read here`); the command still prints and exits 1.
- **`git status` fails alone**: lines the commit comparison found fresh become `unknown` (fail closed).
- **A cited commit not in the clone**: by digest if pinned, else `unknown`. An ambiguous abbreviation is treated as missing.
- **A malformed line, a duplicate id, no source line**: `invalid` or `unsourced`, never trusted, reason named with its line.
- **A file in `.dk/ground/` that is not an area note**: ignored with a warning naming it.
- **A named area with no note**: exit 2, naming the areas that exist.
- **`ground pin` interrupted**: each file is replaced whole or not at all.
- **The measurement cannot measure**: the record is still appended, with the reason from the closed list, and the exit is 1.

## Testing strategy

Each code row has a test row first. Its tests are committed `xfail(strict=True, raises=…)` and recorded red in `research/red-first.md`, against code its code row has not yet changed.

| Test (file) | Proves | Red before its code row because |
|---|---|---|
| `test_cite_parses_a_source_line_and_names_a_malformed_one` (unit, `test_ground.py`) | FR-002 | `dkify.ground` does not exist (`ModuleNotFoundError`) |
| `test_facts_read_ids_claims_and_lines` (unit) | FR-001, FR-003 (unsourced, duplicate) | as above |
| `test_check_rule_table` (unit): every row of the state table on a temp repo | FR-003, SC-002 | as above |
| `test_a_pinned_fact_survives_a_squash_merge` (unit): bare origin, squash merge, branch deleted, fresh clone | FR-003, FR-006, SC-003 | as above |
| `test_check_costs_two_git_calls_whatever_the_count` (unit, wrapped `paths.git`) | FR-007, SC-004 | as above |
| `test_pin_writes_only_digests_and_is_idempotent` (unit) | FR-006, US3-4 | as above |
| `test_check_fails_closed_without_git` (unit) | edge cases | as above |
| `test_two_hundred_facts_are_judged_fast` (unit, `@pytest.mark.timing`) | SC-004 | as above |
| `test_a_fact_goes_stale_when_its_file_changes` (acceptance, `test_ground.py`) — **the planted violation** | Done-when 1, FR-004, FR-005, SC-001 | `dkify ground` is not a command: argparse exits 2 (`AssertionError`) |
| `test_an_unrelated_change_leaves_a_fact_fresh` (acceptance) — **the control** | FR-003, SC-001 | as above; it must stay green after T006 |
| `test_status_exit_codes_and_messages` (acceptance) | FR-004, edge cases | as above |
| `test_pin_then_squash_merge_keeps_the_fact_fresh_in_a_fresh_clone` (acceptance) | US3, SC-003 | as above |
| `test_pin_changes_nothing_but_digests` (acceptance) | FR-006 | as above |
| `test_a_note_written_before_a_plan_passes_the_plan_gate` (acceptance) — control | R6 | **green before the change**: the plan gate already lets `.dk/` through (`hooks.py:498`); unmarked |
| `test_a_task_that_writes_a_note_commits_it` (acceptance) — control | R6 | **green before the change**: `.dk/ground/` is an ordinary path (`taskrun.py:338-341`); unmarked |
| `test_codex_allows_ground_status_but_not_pin` (unit, `test_codex_guards.py`) | FR-012 | the rendered `.codex/rules/dkify.rules` has no `ground` rule (`AssertionError`) |
| `test_planning_bodies_read_and_write_the_notes` (unit, `test_skill_lint.py`) | FR-008, FR-009 | the bodies do not mention the notes (`AssertionError`) |
| `test_the_grounding_lint_catches_a_body_that_skips_the_notes` (unit) — planted | FR-008 | **green when written**: it runs the lint helper T007 adds on a temporary body without the read and expects it named; unmarked |
| `test_the_window_runs_from_the_last_prompt_to_the_first_spec_write` (unit, `test_run_usage_ground.py`) | FR-011, US4-2 | `run_usage.ground` does not exist (`ModuleNotFoundError`) |
| `test_a_shell_write_of_the_spec_ends_the_window` (unit) | FR-011 | as above |
| `test_each_reason_it_cannot_measure` (unit, parametrized over the five reasons) | FR-011, US4-3 | as above |
| `test_the_record_is_appended_once_unless_recompute` (unit) | FR-011 | as above |
| `test_nothing_from_the_transcript_enters_the_record` (unit, canary string) | contracts/cli.md privacy rule | as above |
| `test_feature_new_records_the_agent_session_id` (acceptance, `test_ground.py`) | FR-010, US4-1 | the event has no `agent_session_id` (`AssertionError`) |
| `test_core_line_budget` (existing) | SC-006 | red after T003 until #743 lands; accepted (R9) |
| `test_skill_lint.py` size test (existing) | bodies ≤ 9 KiB | — |

How each new check is proven to catch:
- **Staleness**: the acceptance test commits a fact citing `src/a.py`, sees it fresh (exit 0), then plants the violation, a change to `src/a.py` committed, and expects `STALE` before the claim, the file and the commit named, and exit 1. Its control, a commit to another file, must leave the fact fresh. The unit rule table plants every other state.
- **Pin**: the squash-merge test plants the orphaned commit (branch deleted, then `git clone --no-local`, since a plain local clone copies unreachable objects) and expects the pinned fact fresh and its unpinned twin unknown. It then plants a fixture change and expects stale.
- **Guidance lint**: the planted case runs the lint helper on a temporary body without `dkify --json ground status` and expects it named.
- **Measurement**: each unmeasured reason is planted by removing one input from a copy of the fixture (the session id, the transcript, the spec write, the event, every message in the window).

**Gate**: the repo's one gate, `pytest` (`.dk/config.toml`: `uv run pytest -n auto -m "not timing" -x`). Planning ran no gate. T013 runs it once for the whole feature, and the timing tests serially.

## Rollout

- No migration: `.dk/ground/` does not exist until a note is written. Nothing reads it on a hook path.
- `feature.new` gains one field; readers that ignore unknown fields are unaffected (the event log is add-only).
- The bodies change for every project at its next `dkify sync`. A project with no notes sees `ground: no notes yet` (exit 3) and the bodies say to start the area's note.
- Reversal: revert the PR. Notes stay as plain markdown; older dkify ignores them.
- SC-005's live proof (T014) waits for Philipp to start the runs.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D-2026-10-20-ground-note-format) | Area files with `## <id>: <claim>` facts and one-line `Sources:`/`Proof:` source lines; `.dk/ground/` an ordinary committed path | Hand-writable, two regexes to parse, stable ids to cite; committed with the task or planning run that wrote it (R1, R6) | YAML front matter or JSON sidecars; HTML comments; one file per fact; a pipeline path |
| 2 (D-2026-10-20-ground-staleness-rule) | Object ids at the commit vs HEAD in one `cat-file` batch plus one `status`; digests from `ground pin` for missing commits | Exactly #710's diff rule in two calls; squash merges orphan every branch commit (R2, R3; spikes) | One `git diff` per fact or commit; cite only base commits; no digest; digest only |
| 3 (D-2026-10-20-no-ground-check-leg) | `dkify check` gets no grounding leg | A stale fact is a cache miss, not a defect; 742 adds a check for nodes that must be current (R8) | A failing leg; a warning-only leg |
| 4 (D-2026-10-20-ground-cost-measurement) | Core records the session id on `feature.new`; repository-only `run_usage ground` measures the window and appends `ground.usage` | The transcript reader is repository-only (D008); the session id is the one fact only `feature new` has (R7) | Transcript scan to find the session by a `feature new` call (fragile); move the reader into core (~1,700 lines) |
| 5 | Per-path staleness; the symbol is a pointer | Can only over-report; a symbol parser per language is out of proportion (R4) | Diff hunks matched to symbols |
| 6 | External facts cite a file in the repo; none is `unsourced` | Only a file can be checked for change (R5) | Probe commands or URLs as sources; time-based expiry (not asked) |
| 7 | The seam is `cite`/`check`/`pin` in `ground.py`, fixed by `contracts/seam.md`, for 742 | One staleness rule for notes and nodes; 742 adds no second one (R10) | A shared module of its own (more files, same lines); 742 copying the rule |

## Core lines

Counted as `test_core_line_budget` counts (non-blank lines of `src/dkify/**/*.py`). Base: 13,489 at `07e8476b`, `CORE_LINES = 13500`.

| Area | Lines added |
|---|---|
| `ground.py`: docstring, imports, `FACT`, `CITE` | 10 |
| `ground.py`: `cite()`, `facts()` | 18 |
| `ground.py`: `check()`, `_digest()` (the seam) | 30 |
| `ground.py`: `status()` | 14 |
| `ground.py`: `pin()` | 12 |
| `ground.py`: `cmd_ground()`, `register()` | 14 |
| `cli.py`: `COMMAND_MODULES` | 1 |
| `features.py`: `import os`, `agent_session_id` | 2 |
| **This feature** | **about +101** (13,489 to about 13,590) |

Over 13,500 by about 90; under the 15,000 of Nick's #743. Philipp accepted on 2026-10-20 that the stacked PRs fail the budget test until #743 merges. T012 trims before the final proof; T013 records the measured count. `scripts/`, the template, the bodies and the tests add no core line.

## Risks

- **Core line budget**: about +101 over a budget with 11 lines free. Mitigation: Philipp's acceptance; T012 trims; the measured count goes in the PR. `CORE_LINES` is never edited here.
- **Notes that nobody re-verifies go stale and stay stale.** That is safe (never trusted), but a cache full of stale facts saves nothing. Mitigation: the bodies re-verify what a run relies on and pin; `ground status` shows the backlog. #711's model check is the strict counterpart.
- **Per-path staleness over-reports** in large files (a fact about one function goes stale when another function in the file changes). Mitigation: cite the narrowest path; the re-check is cheap when the claim still holds (re-cite, pin).
- **Fresh external facts can be wrong** when the external system changed and the fixture did not. Mitigation: stated in the template and UPGRADING; a `Re-check by:` date is a possible follow-up.
- **The measurement depends on Claude Code's transcript layout**, verified on 2.1.278–2.1.291 by 004. Mitigation: structure-only fixtures pin it; an unknown layout gives `transcript-missing` or `window-empty`, never a wrong number.
- **SC-005 may not hold on a first try**, because one run of each kind is noisy. Mitigation: T014 records the numbers whatever they are and says so; if B is not lower than C, the row is red and reported, not re-run until it passes.
- **Sibling conflicts**: `UPGRADING.md` (appended bullet), `capabilities.toml` (a new row), `cli.py` (`COMMAND_MODULES`) and `test_skill_lint.py` (the CLI map) may conflict textually with 739, 740, 742 and 743, which are cut from the same base. Resolution is keep-both. 742 also edits `ground.py` only if this contract changes.
