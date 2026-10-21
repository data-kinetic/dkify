# Implementation plan: grounding notes, verified facts about the system as it is, trusted only while their sources are unchanged

**Feature**: `741-grounding-notes`   **Spec**: `spec.md`   **Date**: 2026-10-20 (re-scoped against dkify 3.9.0, `origin/main` 36690320; this branch merges it at f38b5d62)

## Summary

v3.9 shipped the mechanics of #710 (005 T015, 4d7415b4, merged in #746):
- `.dk/ground/<area>.md` notes whose facts are bullets ending in `[src: … @ <sha>]` or `[probe: … @ <sha>]`;
- #710's staleness rule;
- `dkify ground status` (`src/dkify/ground.py:3-65`).

What it does not do is the half that makes the notes pay:
- the planning commands do not read, trust, re-verify or write them;
- `/dk-auto` does not commit them, nor the decisions `/dk-plan` appends to `.dk/memory/decisions.md`;
- Codex prompts for the read;
- nothing measures whether a second planning run in an area costs less.

This feature adds only that half, with no line in `src/dkify`:
- **The guidance**: `/dk-specify` and `/dk-plan` read `dkify --json ground status` before code, trust only facts listed neither stale nor unverifiable, re-verify what they rely on, and write back in v3.9's format. They cite the merge-base with the default branch when the cited paths are unchanged on the branch, so the commit survives any merge. A note template, `share/templates/ground.md`, holds the format.
- **`/dk-auto`**: it reads facts a brief cites through the report. Its commit step stages `.dk/memory/decisions.md` and, when written, `.dk/ground/`.
- **The brief template** asks for facts already in `.dk/ground/` to be cited by area.
- **Codex**: two allow rules let `dkify ground status` run without a prompt.
- **The measurement**: repository-only `scripts/ground_cost.py`, on core `dkify.usage`'s transcript readers, counts a planning session's tokens from its first prompt to the first write of `spec.md`. It appends a `ground.usage` record to the measured project's run log.
- **The proof**: three live runs prove the saving. A person starts them (held row T014).

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | none new. v3.9's `dkify ground status` (`ground.py:51-65`); core `dkify.usage` transcript readers (`usage.py:49-125`, `:173-188`) and `dkify.hooks.shell_targets` (`hooks.py:441`) for the measurement |
| Storage | `.dk/ground/<area>.md` (committed, v3.9's format); `ground.usage` lines in the measured project's `.dk/runs/events.jsonl` (`data-model.md`) |
| Testing | `uv run pytest`: a guidance lint and a plan-gate control in `tests/unit/test_ground_guidance.py`, the Codex rule in `tests/unit/test_codex_guards.py`, and the measurement in `tests/unit/test_ground_cost.py` on structure-only transcripts in `tests/fixtures/ground-usage/` |
| Target platform | the agent command bodies (Claude, Codex, OMP); the measurement runs from a dkify checkout |
| Performance goals | none new. v3.9's report runs one `git diff` per fact; 200 facts took 1.2 s end to end, `uv run` start-up included (2026-10-20) |
| Constraints | `CORE_LINES = 15100` (`tests/acceptance/test_budgets.py:16`), with 15,075 used on 36690320 and 25 free for the whole 739–743 stack and #792; this feature adds 0. Command bodies ≤ 9 KiB (`tests/unit/test_skill_lint.py:16`): `dk-auto.md` is 4,474 bytes, `dk-specify.md` 2,741 and `dk-plan.md` 3,809. Command descriptions are unchanged, so the AGENTS.md block (`AGENTS_BLOCK_BYTES`, 8 KiB) is unchanged |

No `NEEDS RESEARCH` remains: research.md R1–R11. R11 is the v3.9 re-scope.

## Principles check

- **1. Plan before code**: this plan, and `tasks.md` with every file declared. Every behaviour change has a red-first test row.
- **2. Verify before done**:
  - each change row `[needs:]` its test row, whose tests are committed as `xfail(strict=True, raises=…)` and recorded red in `research/red-first.md`;
  - each new check has a planted violation that it catches, and a control that stays green (Testing strategy);
  - T013 runs the full gates once on the final head and the quickstart by hand.
- **3. Small, reviewable changes**: 7 runnable rows; one PR.
- **4. Say what you could not do**:
  - SC-005 needs live agent runs that spend tokens, so T014 is held for Philipp to start, with its evidence file named;
  - Codex and OMP planning runs are unmeasured (spec Assumptions);
  - a probe fixture added on a squash-merged branch turns unverifiable after the merge (spec US3).
- **5. Leave the tree clean**: notes are committed files; the measurement writes only to the measured project's `.dk/runs/`.
- **Active tags**: none. This repo's rules are its tests:
  - the core line budget, which this feature leaves unchanged;
  - the capability ledger (`tests/test_capabilities.py`);
  - the skill lint;
  - the dogfood test.
- **AGENTS.md**: no command, config key or core module changes. The measurement script follows the transcript privacy rule of `dkify usage` (`usage.py:8`): nothing from a transcript but counts, model ids, the version and timestamps.

## Project structure

```
src/dkify/share/templates/ground.md         (new) the note template: v3.9's two fact forms, the trust rule, the citing rule
                                            (merge-base when the cited paths are unchanged on the branch, else HEAD), and
                                            the external-fact limit; neutral example facts
src/dkify/share/commands/dk-specify.md      a new step between step 3 (feature new, dk-specify.md:15-19) and step 4
                                            (write the spec, :20): read, trust, re-verify, write back
src/dkify/share/commands/dk-plan.md         step 3 (dk-plan.md:15-19): read the notes before the code; write back what the
                                            plan learned about existing behaviour, with sources
src/dkify/share/commands/dk-auto.md         step 1 (dk-auto.md:42): cited facts read through `dkify --json ground status`;
                                            step 6 (:47): stage `.dk/memory/decisions.md`, and `.dk/ground/` when written
src/dkify/share/templates/intent.md         "What each section becomes" (intent.md:16) and "Current state (verified)"
                                            (:37-39): cite facts already in `.dk/ground/` by area
src/dkify/share/hooks/codex-dkify.rules     two read-only allow rules for `dkify ground status` (after :29)
scripts/ground_cost.py                      (new) the grounding-cost measurement (contracts/cli.md, data-model.md)
tests/unit/test_ground_guidance.py          (new) the guidance lint, its planted cases, the plan-gate control
tests/unit/test_skill_lint.py               CLI map (test_skill_lint.py:19-41) gains "ground": {"status"} and
                                            KNOWN_DK_PREFIXES (:50) gains ".dk/ground/"
tests/unit/test_codex_guards.py             a test beside test_codex_gets_the_read_only_allow_rules (:143-152)
tests/unit/test_ground_cost.py              (new) the window, a subagent's write, a shell write, the unmeasured reasons,
                                            revisions, the canary, the run-log line
tests/fixtures/ground-usage/                (new) structure-only transcripts (main and subagent), expected.json, README.md
CHANGELOG.md                                a `## Unreleased` bullet (folded into the next release by
                                            scripts/bump_version.py:116)
capabilities.toml                           a new row [grounding-guidance] after [grounding-and-model] (capabilities.toml:937-946)
.dk/specs/741-grounding-notes/research/     baseline.md, red-first.md, local-proof.md, grounding-cost-proof.md (T014, held)
```

Nothing under `image/`, `.github/workflows/`, `scripts/bump_version.py` or `scripts/release_image.py`, which #748 changes. Nothing #792 plans touches these paths: its branch is spec-only, and its spec names none of them.

## Design

### Components

- **The note template** (`share/templates/ground.md`): a title line, then an HTML comment with five things:
  - the two fact forms exactly as `ground.py:3-5` parses them;
  - the trust rule (`dkify ground status [<area>]` lists stale and unverifiable facts; every other fact is fresh);
  - the citing rule;
  - "a fresh probe fact means its evidence file is unchanged, not the external system";
  - that other lines are prose.

  One `src:` and one `probe:` example follow, with neutral names (`scheduler`, `jobs.update`). Read with `dkify path templates/ground.md`, which resolves any packaged share file (`cli.py:133-139`).
- **The citing rule**: cite the commit you read the sources at. When `git diff --quiet "$(git merge-base HEAD origin/<default>)" HEAD -- <paths>` succeeds, the paths are unchanged on this branch. Then cite that merge-base, which a squash merge keeps; else cite `git rev-parse --short HEAD`. The rule is worded once in the template; the bodies point at it.
- **`/dk-specify`**: a new step 4, before writing the spec. Later steps are renumbered.
  - Run `dkify --json ground status`. Exit 3 means no notes yet, and the area's note starts in this run.
  - Read the note files of the areas the brief touches, by name and by the paths their facts cite.
  - Take as true only facts the report lists neither stale nor unverifiable, and cite them in the spec by area note (`.dk/ground/<area>.md`) instead of restating them.
  - For a stale or unverifiable fact the spec relies on, re-read its sources, correct the fact, and re-cite it.
  - Write what was learned about how the system works today into `.dk/ground/<area>.md` from the template.
- **`/dk-plan`** step 3: the same read before reading code, the same trust rule, and the write-back of what the plan learned about existing behaviour.
- **`/dk-auto`**:
  - step 1: a brief's cited facts are read through `dkify --json ground status`, and fresh ones are known;
  - step 6: `git add .dk/specs/<feature>/ .dk/memory/decisions.md`, plus `.dk/ground/` when the run wrote notes, because git refuses a path that matches nothing (checked 2026-10-20: `fatal: pathspec '.dk/ground/' did not match any files`, exit 128).
- **The intent template**: "Current state / Evidence" says to cite facts already in `.dk/ground/` by area; "Current state (verified)" says to list such facts as `.dk/ground/<area>.md` references, with `dkify ground status` showing them fresh.
- **Codex**: `prefix_rule(pattern = ["dkify", "ground", "status"], …)` and the `--json` twin, as #765 lists every read both ways. No rule for `dkify model`, whose `init` and `render` write.
- **`scripts/ground_cost.py`**, given `--session`, `--feature`, `[--recompute]` and `[--json]`, run from the measured project's root:
  - **Files**: the session's main and subagent files, through `usage.session_files(usage.projects_root(), sid)`.
  - **Window start**: the time of the main file's first `type: user` line that is a prompt (string content, or a text block and no `tool_result`).
  - **Window end**: the first tool call in any of the session's files that writes `.dk/specs/<feature>/spec.md`. That is `Write`, `Edit` or `MultiEdit` by `input.file_path`, read through `usage._tool_uses`, or a shell call whose `hooks.shell_targets()` over `usage._shell_commands` names the spec.
  - **Tokens**: `usage.usage()` over the main file (`main=True`) and each subagent file (`main=False`), summed; a bucket is null when any part is null.
  - **The record**: appended once per feature and session through `emit.event("ground.usage", …)` (revision 1), or as a new revision with `--recompute`.
  - **Exit**: 0 when measured, 1 when unmeasured, 2 on bad input.

  `_tool_uses` and `_shell_commands` are private to `dkify.usage`. The script names them in one place, and its tests break if they move.

### Data model

`data-model.md`: the `ground.usage` record (`dk.ground-usage.v1`) and its closed list of reasons. The note format is v3.9's (`contracts/note-format.md` points at it).

### Interfaces

- `contracts/note-format.md`: v3.9's grammar as `ground.py` parses it, the trust rule and the citing rule.
- `contracts/cli.md`: the guidance strings the lint holds, the Codex rules, and `scripts/ground_cost.py`.
- The first plan's `contracts/seam.md` (`ground.cite`, `check`, `pin` for 742) is deleted. v3.9's seam is `ground.facts()` (`ground.py:33-48`), and the product model has its own check (`ground.findings`, `ground.py:88-110`).

### Error handling

- **No notes**: the bodies treat exit 3 as "start the note here".
- **`/dk-auto` commit with no notes written**: `.dk/ground/` is left out of `git add`.
- **The measurement cannot measure**: the record is still appended, with the reason from the closed list, and the exit is 1. Bad arguments, or a run outside a dkify project, exit 2 and write nothing.

## Dropped against v3.9

Rows of the first plan (at 07e8476b) that this re-scope removes:

| Row | What it was | Why it is dropped |
|---|---|---|
| T002 | Red-first unit tests for `cite`, `facts`, the state table, pin after a squash merge, the two-git-call cost, no git, timing | The rule they tested is v3.9's: `ground.py:6`, `:42-46`, tested by `tests/unit/test_ground_model.py:62-77` (4d7415b4). The extra states (uncommitted, invalid, unsourced, digest) and the two-call cost are dropped (spec FR-003, FR-006, FR-007) |
| T003 | The seam `ground.py`: `cite`, `facts`, `check`, `_digest`, `pin`, and the note template | `ground.py` exists in v3.9 (`:24`, `:33-48`). The template moves to T008 in v3.9's grammar. 742 does not get `check` or `pin`: v3.9's product model has its own check (`ground.py:88-110`) |
| T004 | Black-box tests of `dkify ground status`: planted change, control, exit codes, a `README.md` ignored; plan-gate and task-verify controls | v3.9's command and its test (`ground.py:51-65`; `test_ground_model.py:62-77`, exits 3, 0, 1 and 2). The plan-gate control moves to T007; the task-verify control is dropped, because `task verify` committing a `.dk/` path is unchanged v3.9 behaviour that no row here touches |
| T005 | Pin and squash-merge acceptance tests; the Codex rule test | Pin dropped (spec US3, FR-006). The Codex rule test moves to T007 |
| T006 | `status()`, `cmd_ground()`, `register()`, `COMMAND_MODULES`, the Codex rule, the lint's CLI map | v3.9: `ground.py:51-65`, `:148-153`, `cli.py:180`. The Codex rule moves to T008, the lint's map to T007 |
| T012 | Trim pass on the `src/dkify` additions | Nothing is added to `src/dkify` |

The first plan's `feature.new` change (FR-010, in T009 and T010) is dropped too: the measured sessions print their own id. T009 and T010 keep their ids and are re-scoped to `scripts/ground_cost.py`.

Decisions of the first plan:

| Decision | Now |
|---|---|
| D-2026-10-20-ground-note-format | Dropped: v3.9's format (`ground.py:3-5`, 4d7415b4) |
| D-2026-10-20-ground-staleness-rule | Dropped: v3.9's rule (`ground.py:6`, `:42-46`); its pin half becomes D-20261020-ground-cite-default-branch |
| D-2026-10-20-no-ground-check-leg | Kept as D-20261020-no-ground-check-leg in `.dk/memory/decisions.md`; v3.9 has no such leg either (`check.py:147-151` is the model's) |
| D-2026-10-20-ground-cost-measurement | Revised as D-20261020-ground-cost-measurement: `scripts/ground_cost.py` on core `dkify.usage`, no `feature.new` change |

The four files under `.dk/memory/decisions/` are deleted. v3.9 keeps decisions in one `decisions.md` with date-slug ids (005 T019, da1cacec).

## Testing strategy

Each change row has a test row first. Its tests are committed `xfail(strict=True, raises=…)` and recorded red in `research/red-first.md`, against code its change row has not yet changed.

| Test (file) | Proves | Red before its change row because |
|---|---|---|
| `test_planning_bodies_read_and_write_the_notes` (unit, `test_ground_guidance.py`) | FR-008, FR-009, SC-002, SC-003 | the bodies do not mention the notes, and `templates/ground.md` does not exist (`AssertionError`) |
| `test_the_grounding_lint_catches_a_body_that_skips_the_notes` (unit), **the planted cases**: a temporary `/dk-specify` body without `dkify --json ground status`, and a `/dk-auto` body whose commit step has no `.dk/memory/decisions.md` | SC-002 | **green when written**: the helper is new in the same row; unmarked |
| `test_a_note_written_before_a_plan_passes_the_plan_gate` (unit), **control** | US2-3 (a note written before `plan.md` exists is not blocked) | **green before the change**: `hooks.py:498` lets `.dk/` through; unmarked |
| `test_codex_allows_ground_status` (unit, `test_codex_guards.py`): both forms allowed, no rule for `dkify model` | FR-012 | the rendered rules have no `ground` rule (`AssertionError`) |
| `test_only_known_cli_commands` and `test_only_known_dk_paths` (existing, `test_skill_lint.py`) | the bodies cite only real commands and paths | **controls**: green before and after, once T007 adds `ground` and `.dk/ground/` |
| `test_the_window_runs_from_the_first_prompt_to_the_first_spec_write` (unit, `test_ground_cost.py`) | FR-011, US4-1 | `ground_cost` does not exist (`ModuleNotFoundError`) |
| `test_a_subagent_or_shell_write_of_the_spec_ends_the_window` (unit) | FR-011 | as above |
| `test_each_reason_it_cannot_measure` (unit, parametrized over the four reasons) | FR-011, US4-2 | as above |
| `test_the_record_is_appended_once_unless_recompute` (unit) | FR-011 | as above |
| `test_nothing_from_the_transcript_enters_the_record` (unit, canary string) | the privacy rule (`usage.py:8`) | as above |
| `test_core_line_budget` (existing) | SC-006 | **control**: green before and after, with the same count |

How each new check is proven to catch:
- **The guidance lint**: the planted cases run the helper on a temporary body without the read, and on a commit step without `decisions.md`, and expect each named. Today's `dk-auto.md:47` is itself the real violation, which T007's strict xfail records.
- **The Codex rule**: red until T008 adds it.
- **The measurement**: each unmeasured reason is planted by removing one input from a copy of the fixture: the transcript, the prompt, the spec write, or every message in the window. The canary string in every text field must appear nowhere in the record or the output.

**Gate**: the repo's one gate, `pytest` (`.dk/config.toml`: `uv run pytest -n auto -m "not timing" -x`). Planning ran no gate.
- T013 runs `dkify gates run` once on the final head. This branch merges `origin/main` (f38b5d62), so `stage close` refuses until a green full run covers that merge (#708, `stage.py:317`).
- The planning-only checks (`dkify graph check`, `dkify tasks`) ran on 2026-10-20.

## Core budget

Counted as `test_core_line_budget` counts: non-blank lines of `src/dkify/**/*.py`. On 36690320 that is 15,075 against `CORE_LINES = 15100` (`tests/acceptance/test_budgets.py:16`), so 25 lines are free for the whole 739–743 stack and Nick's #792. The owner rule is "over budget means trim, not raise" (D-20261018-core-budget-15000).

| Row | Core lines |
|---|---|
| T001, T007, T009, T011, T013, T014 (setup, tests, docs, proof) | 0 |
| T008 (bodies, templates, Codex rules: markdown and a rules file) | 0 |
| T010 (`scripts/ground_cost.py`, outside `src/dkify`) | 0 |
| **This feature** | **0** |

Rules for the build:
- Every row that ends with a commit records the count in its commit message.
- If any row would add a line to `src/dkify`, the row stops before it lands and reports. It never edits `CORE_LINES` or `tests/acceptance/test_budgets.py`.
- The alternatives this plan turned down for budget are named in `research.md` R11:
  - a core `dkify usage ground`, about 35 lines;
  - `dkify ground pin`, about 30;
  - working-tree staleness, about 2.

## Rollout

- No migration. The bodies change for every project at its next `dkify sync`. A project with no notes sees exit 3 from the report, and the bodies say to start the area's note.
- `/dk-auto` now commits `.dk/memory/decisions.md` with the plan: entries `/dk-plan` appended no longer stay uncommitted.
- Reversal: revert the PR. Notes stay as plain markdown.
- SC-005's live proof (T014) waits for Philipp to start the runs.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D-20261020-ground-cite-default-branch) | Planning cites the merge-base with the default branch when the cited paths are unchanged on the branch, else HEAD; no digest pin | The merge-base survives squash and merge commits alike, at 0 core lines; dkify's `main` now merges with merge commits (R11) | `dkify ground pin` (about 30 core lines); cite HEAD always |
| 2 (D-20261020-no-ground-check-leg) | `dkify check` gets no grounding leg | A stale fact is a cache miss, not a defect; v3.9 agrees (R8) | A failing leg; a warning-only leg |
| 3 (D-20261020-ground-cost-measurement) | Repository-only `scripts/ground_cost.py` on core `dkify.usage`, given the session id; the record goes to the measured project's run log | 0 core lines; the measured runs are headless sessions that print their id (R7, R11) | A core `dkify usage ground` (about 35 lines); `feature.new` carrying the session id (2 lines, needed only to find the session) |
| 4 | v3.9's format and rule stand; `ground.py` is unchanged | Notes may already be written to v3.9's grammar, and the rule is #710's (R11) | Re-introducing `## <id>` facts and the extra states |
| 5 | `/dk-auto` stages `.dk/memory/decisions.md` and, when written, `.dk/ground/` | #749's fix, for v3.9's single file; `git add` refuses a path that matches nothing | Leave decisions to a later commit; `git add -A .dk/` (sweeps unrelated changes) |

## Risks

- **Notes nobody re-verifies go stale and stay stale.** That is safe (never trusted), but a cache full of stale facts saves nothing. Mitigation: the bodies re-verify what a run relies on; `ground status` shows the backlog.
- **Per-path staleness over-reports** in large files. Mitigation: the template says to cite the narrowest path.
- **Fresh external facts can be wrong** when the external system changed and the fixture did not. Mitigation: stated in the template.
- **The measurement depends on Claude Code's transcript layout and on two private helpers of `dkify.usage`.** Mitigation: structure-only fixtures pin both; an unknown layout gives a reason from the closed list, never a wrong number.
- **SC-005 may not hold on a first try**, because one run of each kind is noisy. Mitigation: T014 records the numbers whatever they are; if B is not lower than both A and C, the row is red and reported, not re-run until it passes.
- **Sibling conflicts**: the merges may conflict textually, and each resolves by keeping both sides.
  - `CHANGELOG.md` (`## Unreleased`): siblings 739, 740, 742 and 743.
  - `capabilities.toml` (a new row) and `test_codex_guards.py`: the same siblings, and #748, which also edits `capabilities.toml`.
  - `.dk/memory/decisions.md`: `merge=union` (`.gitattributes`) merges the appends.
