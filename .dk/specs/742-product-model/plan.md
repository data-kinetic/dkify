# Implementation plan: a product model of what the system does now, cited by every spec and checked so it cannot drift

**Feature**: `742-product-model`   **Spec**: `spec.md`   **Date**: 2026-10-20

## Summary

The product model is committed markdown, `.dk/model/<area>.md`. Each node is a grounding fact (741) with more lines in it: `For:`, `Changed by:`, invariants `**<AREA>-<n>**`, and at most one generated section (`contracts/node-format.md`).

One new core module, `src/dkify/model.py`, does four things on the seams of the features below it:
- it judges every node's source lines with 741's `ground.check`, so code that changes without its node fails `dkify check`, and a pinned node survives a squash merge and a shallow clone;
- it checks generated sections against their digest, and only `dkify model render` runs their commands;
- it traces invariants with 740's `check.trace`, called with the areas as the id family;
- it reads every spec at every branch tip through `features.spec_trees`, the ref reading factored out of 676's `taken_numbers`, and names two open features that touch one node.

A `model` leg joins `dkify check` (`check.model = error | warn | off`, default `error`). `dkify model status`, `show` and `render` give the same on demand.

Specs say which nodes they change in one header line, `**Product model**:`. A feature's last task updates those nodes, and the leg checks both at the PR. The agent procedures for seeding and updating the model are a new command body, `/dk-model`. `/dk-specify`, `/dk-plan`, `/dk-tasks`, `/dk-stage` and `/dk-analyze` each gain one step.

The branch is stacked on 740-requirement-trace and 741-grounding-notes. T002 merges both once their code rows are done.

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | none new: `ground.facts`, `ground.check`, `ground.pin` (741, `contracts/seam-use.md`); `check.trace` (740); `features.spec_trees` (factored from `features.py:100-127`); `tags.default_branch` (`tags.py:220-232`); `tasks.parse_text` and `Row.held` (`tasks.py:52-75, 155`); `config.choice` (`config.py:218`); `proc.run` for render commands (`proc.py:151`); `paths.git` (`paths.py:86-92`) |
| Storage | `.dk/model/<area>.md` (committed, `contracts/node-format.md`); `model.render` events in `.dk/runs/events.jsonl` (per checkout) |
| Testing | `uv run pytest`: unit tests on temporary git repositories in `tests/unit/test_model.py` and `test_model_seams.py`; black-box tests through the `dkify` binary in `tests/acceptance/test_model.py` and `test_model_specs.py`; the reduced fixture in `tests/fixtures/model-example/` |
| Target platform | the `dkify` CLI on macOS and Linux, in CI through `dkify check`; the agent command bodies (Claude, Codex, OMP) |
| Performance goals | at most nine git calls per leg, ten when origin cannot be listed, plus the default-branch lookup (FR-015); the local scan of dkify's 166 refs under 0.5 s (SC-006; spike: 42 to 76 ms) |
| Constraints | `CORE_LINES = 13500` (`tests/acceptance/test_budgets.py:16`), 13,489 used at `07e8476b`, over until #743 (accepted); bodies ≤ 9 KiB (`test_skill_lint.py:16`); AGENTS block ≤ 8 KiB (`test_budgets.py:45`); no module on a hook path imports `model`; writes temp-then-`os.replace`; exit codes per AGENTS.md; no name from #711's example repository in any file of dkify |

No `NEEDS RESEARCH` remains: research.md R1–R12.

## Principles check

- **1. Plan before code**: this plan, and `tasks.md` with every file declared. Every behaviour change has a red-first test row.
- **2. Verify before done**:
  - each code row `[needs:]` its test row, whose tests are committed as `xfail(strict=True, raises=…)` and recorded red in `research/red-first.md`;
  - each new check has a planted violation that turns it red and a control that stays green (Testing strategy);
  - T016 runs the full gate once, the timing tests serially, the core count, and the quickstart by hand.
- **3. Small, reviewable changes**: 16 runnable rows, one concern each; one PR after 740's and 741's.
- **4. Say what you could not do**:
  - the core line budget is over until #743 (R12), stated per area;
  - `/dk-model init` is an agent pass, proven by following the body on the fixture (T014), not by a test that starts an agent;
  - the proof on the real repository behind #711 is held for Philipp (T017), with counts only.
- **5. Leave the tree clean**: `model render` writes only area files, atomically, and only the sections it rendered; `/dk-model init` commits nothing; the fixture holds no `.dk/` folder of its own.
- **Active tags**: none. This repo's rules are its tests: the core line budget, the capability ledger (`tests/test_capabilities.py`), the skill lint, the Codex guards and the dogfood test. The plan extends the lint, the guards and the ledger and keeps the rest green, except the core line budget, which Philipp accepted failing until #743.
- **AGENTS.md**:
  - the command registers through `cli.COMMAND_MODULES` with `--help` text on every argument;
  - `emit.result` for every answer, `emit.event("model.render", …)` per rendered section, `emit.warn` for overlaps and ignored files; `--json` works;
  - git through `paths.git`; render commands through `proc.run`, so a signal ends them and what they started;
  - one config key, in `config.defaults.toml` with a comment naming its words, and in `config.CHOICES`;
  - exit codes 0, 1, 2, 3 as AGENTS.md defines them.
- **Open source**: no name from the example repository (its name, files, folders, jobs, features, commits) appears in code, tests, fixtures, specs, decisions or commit messages (`research/model-fixture/README.md`). The fixture test asserts neutral names.

## Project structure

```
src/dkify/model.py                          (new) AREA, BLOCK, SPEC, NODE, BY, INV; areas(), nodes(), spec_line(), finished(),
                                            _read(), open_specs(), overlaps(), trace(), findings(), leg() — the check
                                            (contracts/cli.md, Findings); render(), show(), cmd_model(), register() — the command
src/dkify/features.py                       spec_trees() (new, factored from taken_numbers, features.py:100-127);
                                            taken_numbers() calls it, its three warnings unchanged
src/dkify/ground.py                         (741's module) facts() joins the seam: each fact carries `end` (contracts/seam-use.md)
src/dkify/paths.py                          git() (paths.py:86-92): binary mode when `input` is bytes
src/dkify/check.py                          LEGS (check.py:132): + ("model", …) last, importing dkify.model lazily; the module
                                            docstring's leg list (:3-10)
src/dkify/config.py                         CHOICES (config.py:26-41): "check.model": ("error", "warn", "off")
src/dkify/cli.py                            COMMAND_MODULES (cli.py:148-164): "model"
src/dkify/validate.py                       CORE_COMMANDS (validate.py:465-469): "dk-model"
src/dkify/share/config.defaults.toml        [check] (config.defaults.toml:24-26): model = "error" with its comment
src/dkify/share/templates/model.md          (new) the area template: the node lines, the generated section, invariants, the
                                            two-commit order, how to pick an area name
src/dkify/share/templates/spec.md           a comment line under the header (templates/spec.md:3-4) with the two forms of
                                            **Product model**:
src/dkify/share/commands/dk-model.md        (new) /dk-model init and /dk-model update <node>
src/dkify/share/commands/dk-specify.md      after the spec is written (step 4, dk-specify.md:20): the line, model status, overlaps
src/dkify/share/commands/dk-plan.md         step 3 (dk-plan.md:15): model show; fresh nodes are the current behaviour
src/dkify/share/commands/dk-tasks.md        step 6 (dk-tasks.md:31): the node-update row
src/dkify/share/commands/dk-stage.md        init step 2 (dk-stage.md:24): a stage that changes a node's sources takes its update
src/dkify/share/commands/dk-analyze.md      step 4 (dk-analyze.md:24) and step 6's sources (:31): model status findings
src/dkify/share/hooks/codex-dkify.rules     after `graph waves`: allow `dkify model status` and `dkify model show`
AGENTS.md                                   the generated block's command list gains /dk-model (guarded sync)
tests/fixtures/model-example/               (new) copied from research/model-fixture/ (README, config/, scripts/, src/,
                                            tests/jobs.sh, model/, ground/, specs/)
tests/unit/test_model_seams.py              (new) spec_trees, paths.git bytes, facts `end`
tests/unit/test_model.py                    (new) the fixture checks; nodes, states, markers, spec line, open specs, overlaps,
                                            spec rules, invariants, leg levels, git-call count, the timing test
tests/acceptance/test_model.py              (new) US1, US2, US5 through the binary; exit codes; no model; levels
tests/acceptance/test_model_specs.py        (new) US3, US4 through the binary
tests/unit/test_skill_lint.py               CLI map (:19-41) + "model"; KNOWN_DK_PREFIXES (:50) + ".dk/model/"; test_bodies_exist
                                            (:68-75) + "dk-model"; the model guidance lint and its planted case
tests/unit/test_codex_guards.py             beside test_codex_gets_the_read_only_allow_rules (:140-146): status and show
                                            allowed, render not
capabilities.toml                           (new row [product-model] after [decision-files], capabilities.toml:304-319, or
                                            after 741's [grounding-notes] once merged)
UPGRADING.md                                one bullet under "What changed in 3.5, in one screen" (UPGRADING.md:137)
.dk/specs/741-grounding-notes/contracts/seam.md   the `facts` section (T005)
.dk/specs/742-product-model/research/       baseline.md, merge.md, red-first.md, dk-model-proof.md, trim-pass.md,
                                            local-proof.md, real-repo-proof.md (T017, held)
```

## Design

### Components

- **`model.areas(project, names)`**: `.dk/model/*.md` whose stem matches `AREA`; a warning for any other entry; `KeyError` naming the areas for an unknown name (exit 2).
- **`model.nodes(project, files)`**: `ground.facts` per file; per node the text from `line` to `end`, `For:`, `Changed by:`, and the generated section if exactly one pair of markers is there (else a problem). One `ground.check` over every source line of every node. A node's state is the worst of its lines', `invalid` with a 741 problem, `unsourced` with none.
- **`model.spec_line(text)`**: the first `**Product model**:` line, split on `;`, into `changes` and `relies on` sets of backticked `<area>/<id>`.
- **`model.finished(text)`**: `tasks.parse_text(text).rows` is non-empty and each row is done or held.
- **`model._read(project, asks)`**: `cat-file --batch-check` of `<tree>:<feature>/<doc>`, then `cat-file --batch` of the distinct blob ids, parsed by byte sizes.
- **`model.open_specs(project)`**: `features.spec_trees` with 742's own warnings; the default branch's tree (`tags.default_branch` matched to a ref name); `spec.md` of every feature at every tree, and `tasks.md` at the default branch's tree; finished features dropped; this checkout's specs from disk first, then refs in for-each-ref order, the first copy winning.
- **`model.overlaps(found)`**: per node, each pair of features where one changes it; one warning string each.
- **`model.trace(project, cfg, files)`**: `check.trace` with the areas' capitals as prefixes and `scope = None`.
- **`model.findings(project, cfg, files)`**: node reasons with the fix, hand edits, prefix collisions, duplicate ids, the spec rules for this checkout's open features, then the trace's findings; plus the nodes and the overlaps. Spec rules and overlaps consider only nodes whose area is among `files`, so naming an area never reports another area's nodes as missing.
- **`model.leg(project, state, names=(), asked=False)`**: the level; SKIP rows; findings printed as plain lines (`error`, or asked) or warnings (`warn`); overlaps as warnings; the leg dict.
- **`model.render(project, files)`**: per file, per well-formed section: refuse on uncommitted or unreadable sources; `proc.run(cmd, cwd=project, timeout=120)`; refuse a failure or a marker in the output; replace the body, write the digest, re-cite the first source line at HEAD; one `model.render` event; one atomic write per file; then `ground.pin` over the files; the result.
- **`model.show(project, cfg, files)`**: nodes and the trace; one block per node (`contracts/cli.md`); the JSON result.
- **`model.cmd_model`** and **`register`**: `model` with `action` in `status`, `show`, `render` and `areas` (`nargs="*"`), each with `--help`.
- **`features.spec_trees(project)`**: the ref and tree reading of `taken_numbers`, returning data and printing nothing (`contracts/seam-use.md`).
- **`check.LEGS`**: `("model", lambda project, state: importlib.import_module("dkify.model").leg(project, state))` last. `importlib` is already imported (`check.py:19`).
- **The guidance**: `dk-model.md` and the five body steps (R9), checked by the lint T011.

### Data model

`data-model.md`: the area file, the node and its states, the generated section, the spec line, the feature as the model sees it, the overlap, the finding, and the `model.render` event.

### Interfaces

- `contracts/node-format.md`: the files, the node lines, the generated section, invariant ids, the spec line, an example.
- `contracts/cli.md`: the config key, every finding and warning text, the leg's rows, `model status`, `show` and `render` with exit codes and JSON, and the Codex rules.
- `contracts/seam-use.md`: the 741 and 740 functions used, and the three seams changed (`ground.facts`, `features.spec_trees`, `paths.git`).

### Error handling

- **No git, or git fails**: 741's rule makes every node `unknown` (a finding); the scan finds no refs and uses this checkout; the trace finds no test file. The leg fails closed under `error`.
- **Origin cannot be listed**: one warning, and the scan uses the refs the clone holds (676's behaviour).
- **Origin branches not fetched**: one warning naming them.
- **No default branch**: features count as finished from this checkout's rows; FR-009 does not fire.
- **A malformed node, duplicate id, unpaired marker**: a finding naming it. `render` skips a node whose markers are not one pair.
- **A render command that fails, times out or prints a marker**: that section is left as it was, the failure is reported, the exit is 1, and the other sections are written.
- **Uncommitted changes in a section's sources**: `render` refuses that section.
- **A wrong `check.model` value**: the config leg fails; in `dkify check` the model leg fails closed (`config.choice` raises inside `check.run`); `model status` exits 2.
- **An exception inside the leg**: a FAIL with the trace (`check.py:144-146`).
- **Interrupted render**: each file is replaced whole or not at all; a signal ends the command's process group (`proc.run`).

## Testing strategy

Each code row has a test row first. Its tests are committed `xfail(strict=True, raises=…)` and recorded red in `research/red-first.md`, against code its code row has not yet changed.

| Test (file) | Proves | Red before its code row because |
|---|---|---|
| `test_the_fixture_names_are_neutral`, `test_the_fixture_keeps_the_example_counts`, `test_the_fixture_renders_its_own_inventory` (unit, `test_model.py`) | SC-005, the open-source rule | **green when written**: they check the fixture, not dkify; unmarked controls |
| `test_the_fixture_names_check_catches_a_real_looking_name` (unit) — planted | the open-source rule | green when written: the helper names a copied fixture with one job renamed |
| `test_spec_trees_reads_every_tip_and_its_features` (unit, `test_model_seams.py`) | FR-010, FR-015 | `features.spec_trees` does not exist (`AttributeError`) |
| `test_paths_git_returns_bytes_for_bytes_input` (unit) | R6 | text-mode stdin refuses bytes (`TypeError`) |
| `test_facts_carry_their_last_line` (unit) | R1 | no `end` key (`KeyError`) |
| 676's tests for `taken_numbers` (existing) — control | 676 unchanged | green before and after T005 |
| `test_nodes_and_their_states`, `test_marker_problems`, `test_hand_edit_is_a_finding_and_untouched_is_not` (unit, `test_model.py`) | FR-001, FR-002, FR-004, FR-005 | `dkify.model` does not exist (`ModuleNotFoundError`) |
| `test_spec_line_forms`, `test_finished_needs_every_row_done_or_held`, `test_spec_rules` (unit) | FR-007, FR-008, FR-009 | as above |
| `test_open_specs_reads_every_tip`, `test_overlap_pairs_and_controls` (unit) | FR-010, SC-002 | as above |
| `test_invariants_through_the_trace` (unit) | FR-006 | as above |
| `test_leg_levels`, `test_the_leg_costs_nine_git_calls` (unit) | FR-011, FR-015, SC-006 | as above |
| `test_nothing_on_a_hook_path_imports_model` (unit) — control | FR-015 | green before and after: hooks import no model |
| `test_the_scan_is_fast_on_many_refs` (unit, `@pytest.mark.timing`) | SC-006 | as above (`ModuleNotFoundError`) |
| `test_a_node_whose_code_changed_fails_the_check` (acceptance, `test_model.py`) — **planted** | Done-when 1, FR-002, SC-001 | `dkify check` has no `model` leg (`AssertionError`) |
| `test_an_unrelated_change_passes` (acceptance) — **control** | US1-5 | as above; it must stay green after T010 |
| `test_the_fix_order_survives_a_squash_merge_and_a_shallow_clone` (acceptance) | FR-003, SC-001 | as above |
| `test_a_hand_edited_section_is_reported_and_render_restores_it` (acceptance) — **planted** | Done-when 4, FR-004, FR-005, SC-004 | `dkify model` is not a command: argparse exits 2 (`AssertionError`) |
| `test_check_runs_no_render_command` (acceptance) — **planted** sentinel | FR-005, US2-6 | as above |
| `test_render_refuses_and_reports` (acceptance) | US2-4, US2-5 | as above |
| `test_model_show_prints_each_node_with_the_spec_that_changed_it` (acceptance) | Done-when 3, FR-012, SC-003 | as above |
| `test_model_exit_codes`, `test_check_model_levels` (acceptance) | FR-011, FR-012 | as above |
| `test_no_model_is_a_skip` (acceptance) — **control** | edge cases | as above (the leg row is absent) |
| `test_two_open_branches_that_touch_one_node_are_named` (acceptance, `test_model_specs.py`) — **planted** | Done-when 2, FR-010, SC-002 | no leg, no command (`AssertionError`) |
| `test_no_overlap_without_a_change_or_once_finished` (acceptance) — **controls** | US3-3, US3-4, SC-002 | as above |
| `test_this_checkout_and_unfetched_branches_are_named` (acceptance) | US3-2, US3-5 | as above |
| `test_the_spec_line_rules`, `test_the_last_task_records_the_feature` (acceptance) — planted each, controls `no product change` and a legacy finished spec | US4, FR-008, FR-009 | as above |
| `test_the_bodies_make_the_model_part_of_every_feature` (unit, `test_skill_lint.py`) | FR-013, FR-014 | the bodies do not mention the model (`AssertionError`) |
| `test_the_model_lint_catches_a_body_that_skips_the_model` (unit) — planted | FR-013 | green when written: the helper names a temporary body without `dkify --json model status` |
| `test_codex_allows_model_status_and_show_but_not_render` (unit, `test_codex_guards.py`) | contracts/cli.md (Codex) | no `model` rule (`AssertionError`) |
| `test_dkifys_own_tree_is_what_its_scaffold_renders` (existing dogfood) | AGENTS.md committed | — |
| `test_core_line_budget` (existing) | SC-007 | red from T002's merge (740 and 741 alone pass 13,500) until #743; accepted (R12) |

How each new check is proven to catch:
- **Staleness**: the acceptance test pins the fixture, sees PASS, then plants a commit to `src/job_a.py` and expects `FAIL` naming `jobs/job-a`, the path and the commit. Its control commits to a file no node cites and expects PASS. The squash-merge test plants an orphaned commit (branch deleted, `git clone --depth 1 --no-local`) and expects the pinned node fresh and an unpinned twin `unknown`.
- **Hand edit**: plant one changed cell, expect the finding; render, expect it gone; an untouched rendered model is the control.
- **No command in check**: plant `touch rendered-by-check;` in a render command, run `dkify check`, and expect no file.
- **Overlap**: plant two branches, one without a number; controls: both rely, one finished on the default branch, a single open feature.
- **Spec rules**: plant each of the four; controls: `no product change`, and a finished legacy spec with no line.
- **Invariants**: plant an uncovered id, a duplicate id, a prefix collision (area `fr`) and a test citing an undefined `JOBS-9`; the fixture as it is is the control.
- **Guidance lint**: plant a body without the model step.
- **Fixture names**: plant one non-neutral job name in a copy.

**Gate**: the repo's one gate, `pytest` (`.dk/config.toml`: `uv run pytest -n auto -m "not timing" -x`). Planning ran no gate. T016 runs it once for the whole feature, and the timing tests serially.

## Rollout

- No migration. `.dk/model/` does not exist until a project creates it, and without it the leg is a SKIP and the commands exit 3.
- Every project's `dkify check` gains a `model` row that says SKIP. A project that adopts the model sets `check.model = "warn"` while it seeds, then removes the line.
- The CI template is unchanged: it already runs `dkify check` with `fetch-depth: 0` (`github-ci.yml:32, 73`).
- The bodies change at each project's next `dkify sync`. Without a model, `/dk-specify` and the others skip the new step (exit 3 from `model status`).
- Reversal: revert the PR. Area files stay as markdown, and the spec line is ignored. The `check.model` key left in a config becomes an unknown key, which `dkify check` warns about and does not fail on.
- PR order: #739, #749, #750, then 740-requirement-trace and 741-grounding-notes, then this. Its PR opens after both merge, or as a draft on 741's branch that says it also carries 740.

## Decisions

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| 1 (D-2026-10-20-model-node-format) | A node is a grounding fact with more lines; 741's parser, rule and pin; `facts` joins 741's seam | One grammar and one staleness rule; facts promote to nodes (R1, R2) | YAML or JSON sidecars; a node per file; a second heading grammar |
| 2 (D-2026-10-20-model-render-in-marker) | The render command lives in the start marker; the body's digest in the end marker; only `model render` runs it | The file says how it is made; CI runs no repository command (R3) | A config table; re-rendering in `check`; hashing the sources |
| 3 (D-2026-10-20-model-invariant-prefix) | Invariant ids are the area in capitals; 740's trace runs them; 742 adds duplicates and prefix collisions | The trace has the grammar and exemptions; ids stay unique across branches (R4) | One model-wide prefix; node-qualified ids; a second scanner |
| 4 (D-2026-10-20-model-spec-trees-helper) | Factor 676's ref reading into `features.spec_trees`; 742 reads blobs on top | Fewer lines than a copy, and one place for #523/#704's ref rules (R6) | A second reader in `model.py`; `git log --all` |
| 5 (D-2026-10-20-model-open-spec-overlap) | Open = not finished on the default branch; overlap = one changes, the other changes or relies on; a warning | Catches #711's contradiction, which a changes-only rule misses (R5, R6) | Numbered branches only; failing on overlaps |
| 6 (D-2026-10-20-model-check-level) | `check.model = error \| warn \| off`, default `error`; overlaps always warn | #711 asks the check to fail; adoption is opt-in by files (R7) | Default `warn`; a per-task gate |
| 7 (D-2026-10-20-dk-model-command-body) | `/dk-model init` and `update` are a command body; core has `render`, `status`, `show` | The agent does the work; dkify reports and verifies (R8) | A core `model init`; a section in `/dk-specify` |
| 8 | `Changed by:` is written by the last task and checked at the PR | Squash merges erase which feature changed what (R5) | Deriving it from history |
| 9 | The spec line is one header line; the template carries it as a comment | A comment never counts, so an unfilled template is "no line" (R5) | A section with bullets; a placeholder that parses as empty |
| 10 | The neutral fixture is committed in this feature folder and copied into `tests/fixtures/` by a test row | dkify may go open source: no name from the example lands in dkify (R10) | Copying the real config; inventing a fixture with other counts |

## Core lines

Counted as `test_core_line_budget` counts (non-blank lines of `src/dkify/**/*.py`). Base: 13,489 at `07e8476b`, `CORE_LINES = 13500`.

| Area | Lines added |
|---|---|
| `model.py`: docstring, imports, patterns, `digest`, `_text`, `areas` | 29 |
| `model.py`: `nodes` | 20 |
| `model.py`: `spec_line`, `finished`, `_read`, `open_specs`, `overlaps` | 48 |
| `model.py`: `trace`, `findings` | 32 |
| `model.py`: `leg` | 14 |
| `model.py`: `render` | 28 |
| `model.py`: `show`, `cmd_model`, `register` | 33 |
| `features.py`: `spec_trees`, and `taken_numbers` calling it | 10 |
| `check.py`: `LEGS` entry and docstring | 2 |
| `config.py`: `CHOICES` entry | 1 |
| `cli.py`: `COMMAND_MODULES` | 1 |
| `ground.py`: `facts` carries `end` | 2 |
| `paths.py`, `validate.py`: changed lines only | 0 |
| **This feature** | **about +220** (range 200–235) |

Running totals of the stack:

| | Lines | Total |
|---|---|---|
| `07e8476b` (#739, #749, #750) | — | 13,489 |
| + 740-requirement-trace | about +84 | about 13,573 |
| + 741-grounding-notes | about +101 | about 13,674 |
| + 742-product-model | about +220 | about 13,894 |
| + 739-feature-rename (if it lands first) | about +100 | about 13,994 |

That is over 13,500 by about 394 (494 with 739-feature-rename) and under the 15,000 of Nick's #743. Philipp accepted on 2026-10-20 that the stacked PRs fail the budget test until #743 merges. `CORE_LINES` is never edited here. T015 trims before the final proof; T016 records the measured count. The fixture, the template, the bodies and the tests add no core line.

## Risks

- **Core line budget**: about +220 over a budget with 11 lines free. Mitigation: Philipp's acceptance; the trim pass; the measured count per area in the PR. The model is not cut: every line serves a Done-when bullet or an issue step.
- **740 or 741 change in review after T002's merge.** Their seams (`check.trace`, `ground.check`, `ground.pin`, `ground.facts`) are what 742 calls. Mitigation: `contracts/seam-use.md` names exactly what is used; T002 records both heads; a later change to a seam is merged in again before the PR, and the unit tests fail on a shape change.
- **741's `facts` shape is not fixed yet.** T005 fixes it and adapts 741's `status()` if needed, with 741's tests unchanged.
- **`render` runs committed commands.** It is the same trust as `[gates]` commands, it never runs under `dkify check`, and Codex keeps its prompt for it.
- **A per-task gate that runs `dkify check`** fails every code row that changes a node's sources, because the node is updated by a later row. Mitigation: the template and UPGRADING say that `dkify check` belongs in CI and at stage exits (where `/dk-stage` puts the update in the same stage), not in a per-task gate.
- **Per-path staleness over-reports** in large files (741's limit). Mitigation: cite the narrowest path; re-checking a still-true node is a re-cite and a pin.
- **Area capitals used for other ids in tests** (`API-2` with an area `api`) read as undefined citations. Mitigation: the template says to choose area names whose capitals the tests do not use; the finding names the file and line.
- **Overlap noise from stale branches**: an old branch holding an open feature's earlier spec copy is not used when a newer copy comes first, but a branch for a feature never finished keeps warning. Mitigation: the warning names the branch; deleting the branch ends it.
- **Network**: `ls-remote` in the leg may take up to 10 s offline in CI or on a laptop. Mitigation: 676's bound; the warning says the scan used this clone only.
- **Sibling conflicts**: `UPGRADING.md`, `capabilities.toml`, `config.defaults.toml`, `config.py`, `cli.py`, `check.py`, `features.py`, `test_skill_lint.py`, `test_codex_guards.py`, `codex-dkify.rules` and the bodies are touched by 739-feature-rename, 740, 741 and 743, all cut from `07e8476b`. Resolution is keep-both; a conflict stops the row and is reported, never resolved silently.
- **The fixture leaks a real name.** Mitigation: the fixture test asserts a neutral grammar for every name and path; the plan commit was grepped for the example's names before it was made; T016 greps the branch's diff and commit messages for the names #711's own text quotes, read with `gh issue view 711` at run time and never written to a file.
