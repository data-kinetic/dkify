# Implementation plan: a product model of what the system does now, cited by every spec and checked so it cannot drift

**Feature**: `742-product-model`   **Spec**: `spec.md`   **Date**: 2026-10-20, re-scoped the same day against v3.9.0 (origin/main 36690320)

## Summary

v3.9.0 ships #711's first step in `src/dkify/ground.py` (005 T015, commit `4d7415b4`, merged in `c9ff7d3d`):
- node files `.dk/model/<area>/<name>.md`;
- `dkify model init|render|show`;
- a `model` leg in `dkify check` that fails when a node's cited code changes without the node;
- a warning when another feature branch's spec cites the same node.

This feature finishes #711 on top of it, with three small changes to `ground.py` and guidance.

1. **Done-when 3.** `model show` names the spec that last changed each node. The `git log` call it already makes per node gains `--name-only --full-diff`, and the first `.dk/specs/<feature>/` path in that commit is the spec.
2. **Ask 2.** A `**Tests**:` entry must name an existing file that holds the test. Otherwise it is a finding of the `model` leg.
3. **Done-when 2, in CI.** The overlap scan compares the specs of the active feature *and* of every feature whose spec folder the change touches, so a detached CI checkout reports overlaps. A citation needs a slash (`[model: <area>/<name>]`), so a quoted lane marker such as `[model:mid]` is not read as a node.
4. **Ask 1 and Done-when 4 for config.** Generated lines come from the project's own renderer, which the node cites, checked by a `command` tag in `dkify check`. dkify adds no render code. The reduced fixture shows the pattern end to end.
5. **Asks 3 and 5.** A new `/dk-model` command body (`init`: seed from grounding notes and code, one pass, nothing committed, a review list; `update`) and one step each in `/dk-specify`, `/dk-plan`, `/dk-tasks`, `/dk-stage` and `/dk-analyze`.

Core cost: +6 non-blank lines, measured on a prototype that passes v3.9's model tests and three probes that fail on v3.9 (research.md R2). The hard cap is 8.

The first plan (a new `model.py` of about 220 lines, stacked on 740 and 741) is superseded. See "Superseded by v3.9" below and the `## Dropped against v3.9` table in tasks.md.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | none new. v3.9's `ground.nodes` / `ground.findings` / `ground.cmd_model` (`ground.py:68-145`), `tags.changed_files` (`tags.py:245-256`), `features.active` (`features.py:33-46`), `paths.git` |
| Storage | `.dk/model/<area>/<name>.md` and `INDEX.md` (v3.9); nothing new |
| Testing | `uv run pytest`. Unit: a new `tests/unit/test_model_citations.py` on temporary git repositories. Black box: a new `tests/acceptance/test_model_example.py` on the reduced fixture in `tests/fixtures/model-example/` |
| Target platform | the `dkify` CLI in CI through `dkify check`; the command bodies (Claude, Codex, OMP) |
| Performance goals | no git call added to the `model` leg; `model show` keeps one per node |
| Constraints | `CORE_LINES = 15100`, `src/dkify` at 15,075 on origin/main (25 free for the whole 739–743 stack and #792); body ≤ 9 KiB (`test_skill_lint.py:16`); AGENTS block < 8 KiB (`test_budgets.py:26`) |

## Principles check

- **1. Plan before code**: this plan, and `tasks.md` with every file declared. Every behaviour change has a red-first test row.
- **2. Verify before done**:
  - each code row `[needs:]` its test rows, whose tests are committed as `xfail(strict=True, raises=…)` and recorded red in `research/red-first.md`;
  - each new check has a planted violation that turns it red and a control that stays green (Testing strategy);
  - T016 runs the full gate once, the core count, and the quickstart by hand.
- **3. Small, reviewable changes**: 10 runnable rows, one PR.
- **4. Say what you could not do**:
  - the cuts for the core budget are listed in spec FR-008, FR-010 and FR-011, with what each would cost;
  - `/dk-model init` is an agent pass, proven by following the body on the fixture (T014), not by a test that starts an agent;
  - the proof on the real repository behind #711 is held for Philipp (T017), with counts only.
- **5. Leave the tree clean**: `/dk-model init` commits nothing; the fixture holds no `.dk/` folder of its own.
- **Active tags**: none in this repo. Its rules are its tests: the core line budget, the capability ledger, the skill lint, the Codex guards and the dogfood test.
- **AGENTS.md**: `emit.result` for every answer and `--json` works (the new `spec` key); git through `paths.git`; no new command, key or exit code.
- **Open source**: no name from the example repository appears in code, tests, fixtures, specs, decisions or commit messages (`research/model-fixture/README.md`). The fixture test asserts neutral names.

## Project structure

```text
src/dkify/ground.py                          T020: CITE, the Tests finding, the touched specs, show's spec (+6)
src/dkify/check.py                           T020: the model leg's docstring line (no line added)
src/dkify/validate.py                        T012: "dk-model" in CORE_COMMANDS (no line added)
src/dkify/share/commands/dk-model.md         T012: new body (init, update, generated lines)
src/dkify/share/commands/dk-{specify,plan,tasks,stage,analyze}.md   T012: one step each
src/dkify/share/templates/spec.md            T012: a comment line on citing nodes
src/dkify/share/hooks/codex-dkify.rules      T012: `dkify model show`, both ways, read-only
AGENTS.md                                    T012: re-rendered (guarded two-line sync)
tests/fixtures/model-example/                T003: copied from research/model-fixture/
tests/unit/test_model.py                     T003: the fixture's neutral names and counts
tests/unit/test_model_citations.py           T018 red, T020 green
tests/acceptance/test_model_example.py       T019 (controls green; the spec line red until T020)
tests/unit/test_skill_lint.py                T011 red, T012 green
tests/unit/test_codex_guards.py              T011 red, T012 green
UPGRADING.md, capabilities.toml              T013
.dk/specs/742-product-model/research/        baseline.md (T001), red-first.md, dk-model-proof.md (T014), local-proof.md (T016)
```

## Design

### Components

**`ground.py`, T020.** The prototype is in research.md R2. It is 6 lines over v3.9, ruff-clean, and it passes `tests/unit/test_ground_model.py` unchanged.
- `CITE = re.compile(r"\[model:\s*([\w.-]+/[\w./-]+)\]")` beside `START, END` (`ground.py:25`). Both of v3.9's inline `re.findall(r"\[model:\s*([\w./-]+)\]", …)` calls (`:102`, `:107`) use it.
- In `findings`, inside the node loop (`:96-99`), one finding per `**Tests**:` entry whose file is missing, or whose `::name` part is not in the file's text: `<node>: **Tests** names <entry>, which is not there`.
- In `findings`, `mine` becomes a set: the active feature, plus the third path part of every changed file under `.dk/specs/<feature>/` (`tags.changed_files` is already computed at `:95`). Keep each feature's set of cited ids. Compare every distinct changed-feature pair once, then each changed feature against outside refs. The ref loop skips features in `mine`; warnings name both citing features and retain v3.9's wording. T022 corrects the original node-to-feature dictionary, which lost earlier features sharing a node.
- In `cmd_model`'s `show` branch (`:141-145`), the per-node `git log -1 --format=%h %s` gains `--name-only --full-diff`. The first line is still `last`. `spec` is the first later line matching `\.dk/specs/(\d{3}-[^/]+)/`, or None. The human line gains `spec: <feature>` or `spec: not recorded` after the commit.
- The module docstring (`:8-12`) and `check.py`'s leg docstring (`:11-12`) are edited in place to say the same: Tests entries resolve, and the touched specs count. No line is added.

**Generated lines (FR-004).** The project owns the renderer. The fixture's `scripts/model/jobs.py` rewrites the lines between its own markers in `.dk/model/jobs/inventory.md`, and `--check` exits 1 when they differ. The node cites `config/jobs.json`, `config/channels.json` and the renderer, so v3.9's drift rule catches a config change never rendered. The `MODELGEN` tag (`enforce = [{ command = "python3 scripts/model/jobs.py --check", must_exit = 0 }]`) catches a hand edit in `dkify check`'s tags leg. An unscoped command tag runs in `dkify check` and `dkify tag check`, never per edit (`tags.py:19-23`). `/dk-model` documents the pattern.

**Guidance (FR-013, FR-014), T012.** Each body gains one step, worded so a project without `.dk/model/` skips it:
- `dk-model.md` (new): `init` and `update <area>/<name>…`, and the generated-lines pattern;
- `dk-specify.md`: cite nodes as `[model: <area>/<name>]`, or "no product change"; read the `model` leg's warnings from `dkify --json check` and reconcile each overlap with the other spec;
- `dk-plan.md`: `dkify model show <area>` is the current behaviour;
- `dk-tasks.md`: after the code rows, one row that updates each changed node file and runs `dkify model render`;
- `dk-stage.md`: that row goes in the stage whose code changes the node's cited code;
- `dk-analyze.md`: the `model` leg's failures and warnings, and cited ids that `dkify --json model show` does not list, as findings with `"source": "model"`;
- `templates/spec.md`: one comment line under the header.

### Data model

`data-model.md`. Nothing new is stored. The `show` result gains `spec` per node.

### Interfaces

`contracts/cli.md` (every new string and key) and `contracts/node-format.md` (v3.9's node, the citation, the generated-lines convention).

### Error handling

- A `**Tests**:` file that cannot be read (a directory, a permission error): `is_file()` guards a directory. A read error raises, and `check.run` turns any raise into a FAIL of the leg (`check.py:161-173`). It fails closed.
- `git log` failing for a node in `show`: v3.9's `or ""` stays (`or "\n"`), so `last` is `uncommitted` and `spec` is None.

## Testing strategy

T022 adds detached-checkout regressions with several changed specs citing one node: every changed-feature pair must warn once, and an outside feature must warn with each changed feature. An uncited node and duplicate citations are controls. Record the red-before and green results in `research/review-overlap.md`. The private proof T017 remains deferred.

Red-first, as in every dkify feature: each test row commits its new tests as `@pytest.mark.xfail(strict=True, raises=<the failure>, reason="red until T020: …")`, runs them, and records the red run in `research/red-first.md`. Each test cites the FR and SC ids it proves in its docstring, so `dkify check --trace` counts them.

| Check | Planted violation (red) | Control (green) |
|---|---|---|
| Tests resolve (FR-006, SC-006) | a node naming `tests/test_a.py::test_digest` with no file; then a file without that test | the file holding `test_digest` |
| Lane marker (FR-007, SC-002) | two specs that both quote `[model:mid]` and cite nothing: v3.9 warns about `mid` | the same specs on the prototype: no warning |
| Detached checkout (FR-010, SC-002) | two feature branches citing one node, checked from a detached checkout of one: v3.9 gives no warning | the same from the feature branch: one warning (green on v3.9 too) |
| Show's spec (FR-012, SC-003) | a node changed in a commit with `.dk/specs/004-digest/tasks.md`: v3.9 has no `spec` key | a node changed in a commit with no spec folder: `spec` is null |
| Done-when 1 on the fixture (SC-001) | a commit to `src/job_a.py` | a commit to an uncited file |
| Done-when 4 on the fixture (SC-004) | one inventory cell edited; a config change committed and not rendered | the fixture as copied; after the renderer runs |
| Neutral fixture (SC-005) | a temporary copy with one job renamed to a real-looking word | the fixture |
| Lint (FR-013) | a temporary body without the model step | the shipped bodies |

The acceptance file is mostly controls on v3.9's behaviour: they pass when committed, so they are unmarked. Only the `show` spec assertion is red until T020.

## Rollout

- No migration. Without `.dk/model/` the leg is a SKIP and the new body steps say to skip.
- A project with a model that has a `**Tests**:` entry naming no real test starts failing the `model` leg after upgrading. UPGRADING says so, with the message and the fix (T013).
- The bodies change at each project's next `dkify sync`.
- Reversal: revert the PR. Nothing stored changes shape.
- This PR does not depend on 740, 741, 739 or 743. Its files overlap 741's in `ground.py`, `tests/unit/test_skill_lint.py`, `codex-dkify.rules` and some bodies. Whichever lands second merges main in and keeps both sides.

## Decisions

| # | Decision | Why |
|---|---|---|
| 1 (D-20261020-model-builds-on-v39) | Finish #711 on v3.9's `ground.py` with three changes (+6 lines). The first plan's seven decisions are superseded (list in research.md R8) | v3.9 shipped the node format, the drift rule, the overlap scan and the commands |
| 2 (D-20261020-model-generated-by-project) | Config-generated lines come from the project's renderer, checked by a `command` tag; dkify runs no render command | The tag mechanism exists and fails closed; the core route costs about 17 to 24 lines of a 25-line stack budget (R3) |
| 3 (D-20261020-dk-model-command-body) | `/dk-model init` and `update` are a command body, not core | The agent does the work; dkify reports and verifies (R5) |

## Core budget

Counted as `test_core_line_budget` counts it (non-blank lines of `src/dkify/**/*.py`). Base: origin/main 36690320, `src/dkify` = 15,075, `CORE_LINES = 15100`, so 25 are free for the whole 739–743 stack plus Nick's #792.

| Row | Area | Lines |
|---|---|---|
| T020 | `ground.py`: `CITE` | +1 |
| T020 | `ground.py`: the Tests finding | +2 |
| T020 | `ground.py`: the touched specs, and the comment saying why | +1 |
| T020 | `ground.py`: show's spec | +2 |
| T020 | `ground.py` and `check.py` docstrings | 0 |
| T012 | `validate.py`: `"dk-model"` added to an existing line | 0 |
| | **This feature** | **+6** (prototype, measured; hard cap 8) |

The rest adds no core line: the bodies, the template, the rules, the fixture and the tests.

**Stop-before-over rule.** T020 measures `src/dkify` before and after its change. It lands only if the result is at most `CORE_LINES` on its base and this feature's own delta is at most 8. Otherwise it stops with a blocker naming the count, and does not trim another feature's code or touch `CORE_LINES`. No row edits `CORE_LINES` or `tests/acceptance/test_budgets.py`.

The core route for generated lines (R3, about 17 to 24 more lines) stays out unless the stack's budget is raised or freed for it.

## Superseded by v3.9

What the first plan would have built, and where v3.9 has it (rows: tasks.md, `## Dropped against v3.9`):
- `model.py`'s node reader and area files → `ground.nodes`, one file per node (`ground.py:68-76`);
- commit-anchored source lines, digests and `ground.pin` for squash merges → the merge-base drift rule (`ground.py:95-99`);
- the overlap scan through `features.spec_trees` → v3.9's ref loop (`ground.py:103-109`);
- the `model` leg and its `check.LEGS` entry → `check.py:146-158`;
- `model show`, `model render` (for `INDEX.md`) and the `model` command → `ground.py:113-161`, `cli.py:180`;
- `model status` → `dkify check`'s `model` leg and `model render --check`.

## Risks

- **Core budget.** +6 of 25 free, shared with four sibling features and #792. Mitigation: the stop-before-over rule in T020; the prototype count in R2.
- **A `**Tests**:` entry that names a test by a pattern or a class** (`tests/x.py::TestA::test_b`): the name part `TestA::test_b` is checked as one substring and is not found. Mitigation: the template and `/dk-model` say to name one function per entry. The finding names the entry.
- **The spec that `show` names after a commit touching two spec folders** is the first in git's order. Mitigation: documented in the contract.
- **A per-task gate that runs `dkify check`** fails every code row that changes a node's cited code, because the node is updated by a later row. Mitigation: `/dk-stage` puts the update row in the same stage; the template says that `dkify check` belongs in CI and at stage exits, not in a per-task gate.
- **Sibling conflicts**: `ground.py` (741 may change `facts` or `ground status`), `test_skill_lint.py`, `codex-dkify.rules`, `UPGRADING.md`, `capabilities.toml` and the bodies. Resolution is keep-both; a conflict whose sides cannot both be kept stops the row and is reported.
- **The fixture leaks a real name.** Mitigation: the fixture test asserts a neutral grammar for every name and path; T016 greps the branch's diff and every commit message for the names #711's own text quotes, read with `gh issue view 711` at run time and never written to a file.
