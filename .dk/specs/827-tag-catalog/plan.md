# Implementation plan: one tested tag catalog, same-job proof reuse and pull-request modes

**Feature**: `827-tag-catalog`   **Spec**: `spec.md`   **Date**: 2026-10-23, against origin/main 75c944f1 (3.10.1)

## Summary

dkify's packaged tag dictionary becomes a versioned catalog that projects reference instead of copy. The existing
`share/data/tags.toml` gains `major` and `params` per entry and grows from 9 to 27 entries at major 1, each with a
control and a violation fixture. A project writes `[tags.X] use = "dk/X@1"` with parameters, `also` rules and an
optional scope, and a local tag that reuses a catalog id either says `override = "<why>"` or gets a collision
warning. A `command` rule may declare `proven_by` test files: `dkify proof run` records a `dk.proof.v1` envelope in
the CI job's own temporary directory, and the rule passes without re-running its command only when tree, checkset,
dkify build, workflow, run, job, runner and attempt all match and the JUnit report attributes passing tests to every
declared file; any doubt runs the real command. `dkify check --changed --base` lets a pull request narrow the tags leg
when the project opts in (`check.pr_mode`), and dkify, not the workflow, decides when to run in full. The shipped CI
template uses it, pins every action by commit and caches the tool install.

No production code lands before Nick rules on the core-line raise, from a measured Stage 1 spike (T002, T006, T007).

## Technical context

| | |
|---|---|
| Language / version | Python ≥ 3.12, stdlib only (AGENTS.md); dkify runs on 3.14 |
| Primary dependencies | none new. `tags.validate/load/run_rule/run/self_test/catalog/cmd_*` (`src/dkify/tags.py`), `check.leg_tags/run/cmd_check/register` (`src/dkify/check.py`), `config.CHOICES`, `constitution.cmd_apply`, `dkify.build_receipt()`, `proc.run`, `paths.git`, `emit`; `xml.etree.ElementTree` for JUnit |
| Storage | packaged `share/data/tags.toml`, `share/data/tag-tests/<ID>/`, `share/data/checks/*.py`; the proof envelope in `$RUNNER_TEMP/dkify-proof/` (per CI job, never in the tree); `.dk/runs/events.jsonl` events |
| Testing | `uv run pytest`. Unit in `tests/unit/` (temporary git repositories); black box in `tests/acceptance/` (temp repos, isolated `DKIFY_HOME`, the `dk`/`make_repo` fixtures). JUnit samples from the T003 probe in `tests/fixtures/junit/` |
| Target platform | the `dkify` CLI on developer machines, in the per-edit hook and in CI (GitHub-hosted and the just-in-time self-hosted pool) |
| Performance goals | per-edit hook p95 < `HOOK_P95_MS` (80 ms) with 27 entries; `dkify --version` < 60 ms; whole-catalog self-test bound re-measured and set at 2× (SC-009); `dkify check` runs selftests only for the entries a project uses |
| Constraints | `CORE_LINES` 18,350 with 26 free on 75c944f1, all `*.py` under `src/dkify` counted (fixtures and packaged parsers too, N9); principles 2–5; synthetic fixtures only (823: the history becomes public); never push; decisions.md appended only by T007 and T032 |

Unknowns are resolved in `research.md`; three are answered by Stage 1 probes before the code that relies on them:
JUnit attribution and suite-level errors (R3, T003), `RUNNER_TEMP` lifetime (R4, T004/T005) and the core cost (R12,
T002).

## Principles check

- **1. Plan before code.** This plan and `tasks.md`, every file declared. Seven stages, one PR each (S0 is this
  planning PR); every behaviour change has a red-first test row before its code row.
- **2. Verify before done.**
  - Every new mode has an acceptance test with a planted failure (`[GATENEG]`, T027): seven cases, SC-003.
  - Every `proven_by` rejection has its own negative test with a sentinel command; the valid control proves the
    command did not run (T022, 27 verifier tests + 2 producer tests, SC-002).
  - Every catalog entry ships a control (exit 0) and a violation (exit 1) that the self-test runs (SC-001), and the
    used entries' selftests run before any real check (FR-011).
  - T032 runs the full gate once, the timing budgets, the quickstart by hand and the core count.
- **3. Portable core.** Stdlib only (JUnit through `xml.etree`); the two packaged parsers run as
  `{{python}} -I {{dkify_data}}/checks/<name>.py`, no subprocess shell. The hook gains one cached catalog read and no
  printing; `dkify --version` imports nothing new.
- **4. Predictable scaffolding.** `tag add` and `constitution apply` write a reference, never a copy, and refuse
  (exit 2, nothing written) on a missing parameter. The proof envelope is written atomically (temp file +
  `os.replace`) outside the checkout. The catalog is read only from the build, never from a layer.
- **5. Consumer contracts.** CLI help, JSON fields, events, the `dk.proof.v1` schema and the CI template change
  deliberately: `contracts/cli.md`, `contracts/proof-envelope.md`, `contracts/ci-template.md`; JSON fields are
  added, never renamed; a 3.10 consumer config gives the same results apart from collision warnings (FR-028,
  SC-004, T019); `check.pr_mode` defaults to `full`; UPGRADING says every change (T031).
- **6. Optional integrations.** Proof reuse only acts in GitHub Actions and only for rules that declare
  `proven_by`; outside CI everything runs as today.
- **Non-negotiables.** Budget, merge and release authority are the owner's: T007 is held for Nick's ruling, no row
  edits `CORE_LINES` before it, Nick cuts 3.11.0. Enforcement stays truthful: absence never becomes success (a
  missing proof test file FAILs; VERSN with a missing spec FAILs), and every doubt falls back to more checking.
- **Active tags.** None in this repository (`check.require_tags = false`); its rules are its tests: the core line
  budget, the hook and `--version` budgets, the capability ledger, the skill lint, the attribution check.
- **AGENTS.md.** New flags carry `--help` text; every answer goes through `emit.result`; `--json` works; git through
  `paths.git`; no new exit code (2 usage, 1 failure, as today).
- **Open source (823).** Fixture text, entry titles, messages and fixes are neutral: no repository, product, host,
  person or Plane id. The seeds' sources are named only in this spec folder's contracts, by public repository name.

## Project structure

```text
src/dkify/tags.py                         S2 T009 resolve/validate/load/catalog cache/built-ins; T011 list/add/--param/
                                          tag check warnings; T012 self_test params; S4 T023 run_rule proof hook and
                                          missing-file FAIL; S5 T026 changed_files(base), tag check --base; T028 run
                                          seconds, tag check selftest-first
src/dkify/constitution.py                 S2 T011 cmd_apply writes a reference, takes --param
src/dkify/context.py                      S2 T011 the AGENTS block's tag table reads resolved titles and severities
src/dkify/proof.py                        S4 T021 new: tree_id, identity, checkset, junit, record, cmd_run, register;
                                          T023 reused() (the verifier)
src/dkify/cli.py                          S4 T021 COMMAND_MODULES += "proof"
src/dkify/check.py                        S5 T026 register --changed/--base, mode(), run(), cmd_check, check.mode event;
                                          T028 leg_tags narrowing, empty-narrowed PASS, selftest-first, collisions, seconds
src/dkify/config.py                       S5 T026 CHOICES["check.pr_mode"]
src/dkify/share/config.defaults.toml      S2 T012 tags doc (use, params, also, override); S4 T023 proven_by doc;
                                          S5 T026 [check] pr_mode, docs_paths
src/dkify/share/data/tags.toml            S2 T009 major = 1 on the 9 entries; T012 TYPED@1 redefined;
                                          S3 T013/T014/T015/T017 the 18 new entries and NOLOG's re-seed
src/dkify/share/data/tag-tests/<ID>/      S2 T012 TYPED (params.toml, non-Python fixtures); S3 one control/ and
                                          violation/ per new entry, params.toml for parameterised ones,
                                          NOENV/.gitignore re-including its .env fixtures
src/dkify/share/data/checks/              S3 T017 new: fromdigest.py, openapi_versioned.py (packaged parsers, counted)
src/dkify/share/templates/constitution.md S2 T012 C-08 note: TYPED takes two parameters
src/dkify/share/commands/dk-constitution.md S2 T011 references, --param, override
src/dkify/share/templates/github-ci.yml   S5 T029 one check step with --changed --base, sha pins, uv cache, header
src/dkify/share/templates/platform-compat.yml, platform-pin-update.yml   S5 T029 sha pins
.github/workflows/ci.yml                  S5 T030 enable-cache on both setup-uv steps
schemas/dk.proof.v1.json                  S4 T021 new public schema (keywords usage.problems implements)
tests/acceptance/test_budgets.py          S2 T007 CORE_LINES as Nick rules, with the ruling's comment line
tests/unit/test_tags_catalog.py           S2 T008 red, T009/T012 green: resolution, collisions, placeholders, params
tests/unit/test_tag_catalog_cli.py        S2 T010 red, T011 green: tag add/list/check, constitution apply, the hook
tests/acceptance/test_memory_hygiene.py   S2 T010 tag add writes a reference; available list from the catalog
tests/unit/test_constitution.py           S2 T010 C-08 with and without --param
tests/unit/test_tags_dictionary.py        S3 T013–T018 IDS grows to 27; the self-test bound re-measured (SC-009)
tests/unit/test_catalog_parsers.py        S3 T016 red, T017 green: FROMDIGEST and VERSN parsers
tests/fixtures/consumer-3.10/             S3 T019 a 3.10.1-era consumer config and its recorded 3.10.1 results
tests/acceptance/test_catalog_upgrade.py  S3 T019 SC-004: same results under the new version, warnings only
tests/fixtures/junit/                     S1 T003 the probe's sanitised JUnit reports and a README of how each was made
tests/unit/test_proof.py                  S4 T020 red, T021 green: tree id, identity, checkset, record, proof run
tests/unit/test_proof_verify.py           S4 T022 red, T023 green: the 27 verifier cases with a sentinel
tests/acceptance/test_proof_run.py        S4 T024: proof run then tag check in a simulated job; schema; help texts
tests/unit/test_check_changed.py          S5 T025 red, T026 green: the mode table, force-full, deleted/renamed, base
tests/acceptance/test_check_modes.py      S5 T027 red, T028 green: the seven planted-failure mode cases
tests/acceptance/test_ci_template.py      S5 T029 the template's step, pins, cache; ACTPIN@1 over all three templates
tests/test_uv_pin.py                      S5 T030 the uv cache is on in dkify's own CI
UPGRADING.md, CHANGELOG.md, README.md, GETTING_STARTED.md, docs/development.md, capabilities.toml   S6 T031
.dk/memory/decisions.md                   T007 (the budget ruling) and T032 (the D-entries below), rebased that day
.dk/specs/827-tag-catalog/research/       baseline.md (T001), spike.md + spike.patch (T002), junit-probe.md (T003),
                                          runner-temp.md (T004, T005), budget-ask.md (T006), red-first-s2…s5.md,
                                          selftest-timing.md (S3), final-proof.md (T032)
```

## Design

### Components

**Catalog and resolution (S2, `tags.py`).**
- `catalog()` gains `functools.lru_cache` (one parse per process; tests call `cache_clear`).
- `USE = re.compile(r"^dk/([A-Z][A-Z0-9_]{1,15})@([1-9][0-9]*)$")`. `resolve(tag_id, raw, catalog)` returns the raw
  table a 3.10 `validate()` would read, plus `ref` and `overrides`, or problems:
  - `use`: look up `tag_id` (major 1) or `"<tag_id>@<major>"`; refuse `enforce`/`title` beside it, an id ≠ the key, an
    unknown id or major (naming the underscore form of a hyphenated id), missing params (naming each and the
    `--param` form); merge `severity`, `active`, `fix`, `scope` (replaces), append `also` rules after the entry's;
    substitute `{{name}}` in `command`, `file_exists`, scope globs and `proven_by` items only, splice a list param
    named alone as a list item, refuse an unknown placeholder or an unused declared param.
  - `override`: non-empty reason, no `use`; the local rules run; `overrides = {ref, reason}`.
  - neither, id in the catalog: a collision; the local rules run; the id is added to the collisions list.
- Built-ins `{{python}}` (`sys.executable`) and `{{dkify_data}}` (`paths.PACKAGE_SHARE / "data"`) are substituted in
  the same walk, for entries and local tags alike, so S3's parsers need no change to `tags.py`.
- `validate()` accepts `major` and `params` on catalog entries and `proven_by` (a list of non-empty strings) on
  `command` rules only. `load()` resolves every configured tag and keeps a module-level list of collisions; it
  prints nothing, so the per-edit hook stays silent (FR-006, SC-005).
- `self_test()` reads `tag-tests/<ID>/params.toml` when present and resolves the entry with those params before
  copying each fixture tree into a temporary repository.

**CLI (S2).** `tag add <ID>` on a catalog id without check flags writes `use` + `params` from repeatable
`--param NAME=VALUE`; with check flags it is local, as in 3.10. `tag list` prints `dk/<ID>@<major>`, overrides with
their reasons, one warning line per collision with its fix, and available entries with their ref and params.
The AGENTS block's tag table (`context.py`) reads resolved tags, so a reference shows the catalog's title.
`tag check` prints the collision warnings once before results and records `tag.collision`. `constitution apply`
writes references and takes `--param`. Every string is in `contracts/cli.md`.

**TYPED@1 (S2, R9).** Two `command` rules `{{typecheck}}` and `{{no_any}}`; `params.toml` holds stand-in commands
(`test -f typecheck.ok`, `! test -f any.marker` style), the control tree satisfies them and the violation does not.
The Python return-annotation grep and its `.py` fixtures retire. `constitution.md` C-08 says TYPED takes two
parameters.

**Catalog content (S3).** 18 new entries and NOLOG's re-seed in three serial batches (all edit `tags.toml`), then
the two packaged parsers with their entries, per `contracts/catalog-v1.md` §3–4. NOENV's `.env` fixtures are tracked
through `tag-tests/NOENV/.gitignore` (outside the copied trees) and the control's own `.gitignore`, with content
`EXAMPLE=placeholder`. ACTPIN's and PRRUNNER's fixtures are workflow YAML under `share/data`, never `.github/`, with
no `setup-uv` step.

**Proof (S4, `proof.py`).** Producer and verifier per `contracts/proof-envelope.md`:
- `tree_id(root)`: copy `.git/index` (via `git rev-parse --git-path index`) to a temp file, `GIT_INDEX_FILE` to it,
  `git add -A`, `git write-tree`; None when `git ls-files -v` shows `h` or `S`, or on any git failure.
- `identity()`: run, job, runner, attempt, workflow ref from the environment; `in_ci()` = `GITHUB_ACTIONS == "true"`
  and `GITHUB_RUN_ID` set.
- `checkset(project, argv, junit)`: sha256 of canonical JSON of the resolved active tags, argv and junit path.
- `record()`: identity before and after the command; tree changed or None → `proof.refused`; else atomic write to
  `$RUNNER_TEMP/dkify-proof/<sha256(junit path)>.json`.
- `reused(project, tag, rule)` → `(outcome, reason, detail)`: the verifier order of the contract; attribution
  keeps only the rules T003 shows are needed; every exception → `("fallback", "exception", …)`.
- `tags.run_rule`: before a `command` rule with `proven_by` runs, a missing declared file is a FAIL; then
  `proof.reused`; `proven` → PASS with the contract's detail; anything else runs the command as today. Each
  decision records `tag.proof`.
- `cmd_run`: `dkify proof run --junit P -- cmd…`, `proc.run(argv, stdout=None, stderr=None)` (R14), exit = the
  command's.

**Modes (S5, `check.py`).**
- `mode(project, changed_flag, base)` → `(mode, reason, paths)`; the first matching row of `contracts/cli.md`'s mode
  table decides; the whole function is wrapped so any exception is `full` with `error <Type>: <message>`.
- Changed paths: `git diff --name-status -z <merge-base(base, HEAD)> HEAD`; a `D` or `R` status forces full (R6).
- `tags.changed_files(root, base=None)` diffs against `base`'s merge-base when given; `tag check --changed --base`.
- `leg_tags`: selftests of the used catalog entries first (fail → FAIL before real checks); in `docs`/`affected`
  mode pass the changed paths to `tags.run`; nothing in scope → the empty-narrowed PASS line; collisions printed
  once; per-leg and per-tag `seconds`.

**Template and CI (S5).** `contracts/ci-template.md`: one check step, no step condition; `--changed --base
"${BASE:-}"`; every `uses:` of the three shipped workflow templates pinned to a 40-hex commit with the version in a
comment (shas resolved at implementation time and recorded in the row's commit message); `setup-uv` with
`enable-cache` keyed on `.github/dkify.pin`. dkify's own `ci.yml` gains `enable-cache: true` on both `setup-uv` steps.

### Data model

`data-model.md`: catalog entry, reference, override, collision, resolved tag, fixture set, proof envelope, proof
decision, check mode, timing.

### Interfaces

- `contracts/catalog-v1.md`: data format, consumer syntax, resolution table, the 27 entries, fixture rules.
- `contracts/proof-envelope.md`: producer, fields and bindings, verifier order, reason codes, attribution, threat
  model.
- `contracts/cli.md`: every flag, help text, output line, config key, JSON field and event.
- `contracts/ci-template.md`: the shipped workflows and dkify's own CI.
- `contracts/dkav3-deviations.md`: the four proposed departures from the dk-alchemy-v3 contract (N14), for its lead.

### Error handling

- **A reference that cannot resolve** (unknown id/major, missing param, `use` with `enforce`): the tag is refused
  like any invalid tag today: `tag check`/`dkify check` FAIL naming it, and the hook's existing refusal path applies.
- **A collision**: never an error in 3.11; the local rules run; warnings in list/check only.
- **Proof**: every failure to read or judge proof runs the real command; only a missing declared test file FAILs.
- **Mode decision**: every exception, unknown event, unresolvable base, force-full path or deleted/renamed path
  gives `full`. An invalid `pr_mode` fails the config leg (`config.CHOICES`).
- **A packaged parser that cannot list files** (git missing): exit 2, which the rule reports as a failure, never a
  pass.
- **The self-test of a used entry fails** (a broken build or a monkeypatched entry): the tags leg FAILs before any
  real check, naming the entry and its control/violation exits.

## Testing strategy

Red-first, as in every dkify feature: each test row commits its new tests as
`@pytest.mark.xfail(strict=True, raises=<the expected failure>, reason="red until T0NN: …")` and records the red run
in its stage's `research/red-first-s<N>.md` (one per stage, so Stage 3 and Stage 4 share no file); the code row removes the markers. A new module's tests import it inside each test, so
`ModuleNotFoundError` is the pinned failure and collection never breaks. Controls that already pass are unmarked.
Every test cites its FR/SC ids in its docstring so `dkify check --trace` counts them.

| Proves | Tests | Row | Planted failure (red) | Control (green) |
|---|---|---|---|---|
| FR-001–FR-005, FR-012 resolution | `tests/unit/test_tags_catalog.py` | T008→T009, T012 | each refusal in catalog-v1 §2 (use+enforce, unknown id/major, missing param, unknown placeholder, empty override); a grep pattern with `{{x}}` stays literal | a valid reference resolves to the entry's rules with params substituted, `also` appended, consumer scope applied |
| FR-006 collisions, SC-005 silence | `test_tags_catalog.py`, `test_tag_catalog_cli.py` | T008–T011 | a local NOLOG without `use`: warning in list and tag check | the per-edit hook's output for the same config has no warning |
| FR-007, FR-008 CLI | `tests/unit/test_tag_catalog_cli.py`, `test_memory_hygiene.py`, `test_constitution.py` | T010→T011 | `tag add TYPED` without params: exit 2, nothing written | with params: a reference, `tag check` runs both rules |
| FR-009, FR-010, SC-001 entries | `tests/unit/test_tags_dictionary.py` (self-test of every entry) | T013–T018 | each entry's violation tree (exit 1); a monkeypatched entry that stops catching (exit 0 → FAIL) | each entry's control tree (exit 0) |
| FR-011 selftest-first | `tests/acceptance/test_check_modes.py` case 7 | T027→T028 | a monkeypatched entry whose violation passes: `dkify check` and `tag check` FAIL before real checks | the shipped entries; an edit through the hook runs no self-test |
| FR-013 parsers | `tests/unit/test_catalog_parsers.py` | T016→T017 | tag-only `FROM`, `ARG`-substituted image, unversioned path, missing spec file | `scratch`, an earlier `AS` stage, `@sha256:`, `/v2/x`, `/healthz` |
| SC-009 time bound | `test_tags_dictionary.py` | T018 | — | 27 entries within 2× the measured time |
| FR-028, SC-004 compatibility | `tests/acceptance/test_catalog_upgrade.py` | T019 | — | a 3.10.1 consumer config: same per-rule results as recorded with 3.10.1, collision warnings added |
| FR-014 producer | `tests/unit/test_proof.py` | T020→T021 | tree changes during the command; outside CI | in CI, a clean tree: one envelope, schema-valid |
| FR-015–FR-017, SC-002 verifier | `tests/unit/test_proof_verify.py` (27 cases, control and missing-file also through `also` and a catalog entry) | T022→T023 | every reason code in proof-envelope.md, sentinel written | valid proof: PASS, sentinel not written; missing file: FAIL |
| FR-018 schema, US3 end to end | `tests/acceptance/test_proof_run.py` | T024 | attempt 2 in the same tree runs the command | attempt 1 reuses; the envelope validates against `schemas/dk.proof.v1.json` |
| FR-019, FR-022, FR-023 mode table | `tests/unit/test_check_changed.py` | T025→T026 | each full condition (rows 1–7, error) | docs and affected narrowing |
| FR-020, FR-021, FR-026, FR-027, SC-003, SC-006 | `tests/acceptance/test_check_modes.py` (seven cases) | T027→T028 | a planted violation fails whenever the run is full or the file is in scope | an unchanged file's violation passes in a narrowed run; the empty-narrowed PASS line matches the template guard |
| FR-024, SC-007 template | `tests/acceptance/test_ci_template.py` | T029 | a copy with one `@v4` ref fails ACTPIN@1 | the three shipped templates pass ACTPIN@1 |
| FR-025 own CI | `tests/test_uv_pin.py` | T030 | a `setup-uv` step without `enable-cache` | `ci.yml` |
| FR-029, SC-008 core lines | `tests/acceptance/test_budgets.py` | every code row | — | `src/dkify` ≤ the ruled cap at every commit |
| SC-005 hook and `--version` | `tests/acceptance/test_budgets.py -m timing` | T002 (measured), T032 | — | p95 < 80 ms, `--version` < 60 ms |

Gate: the configured `pytest` gate (`uv run pytest -n auto -m "not timing" -x`) through `dkify task verify`; the
timing budgets run in CI and once in T032. On a shared machine full suites run one at a time.

## Core budget

Counted as `test_core_line_budget` counts it (non-blank lines of `src/dkify/**/*.py`). Base 75c944f1: 18,324 of
18,350 (26 free). The friction re-baseline (824–826, 743, the trim PR) is expected to leave about 40 free; T001
re-measures.

| Stage | Row | Piece | Estimate |
|---|---|---|---|
| S2 | T009 | `resolve`, `validate` keys, `load` collisions, cache, built-ins | 44 |
| S2 | T011 | `tag list`/`add`/`--param`, `tag check` warnings, `constitution apply --param` | 19 |
| S2 | T012 | `self_test` params; TYPED's Python fixtures retired | 0 (+4 −4) |
| S3 | T013–T015 | `.py` fixtures (NODUP's `sys.path` fixture, NOLOG) | ≤ 10 |
| S3 | T017 | `checks/fromdigest.py` (~20), `checks/openapi_versioned.py` (~10) | 30 |
| S4 | T021 | `proof.py` producer, `cli.py` | 70 |
| S4 | T023 | verifier, `run_rule` hook, missing-file FAIL | 42 |
| S5 | T026 | `mode()`, flags, `changed_files(base)`, `CHOICES` | 25 |
| S5 | T028 | `leg_tags` narrowing, empty PASS, selftest-first, seconds | 14 |
| | | **Total** | **≈ 250 (range 215–300)** |

**The ask (T006).** The measured spike total (T002) plus about 30 lines of slack, minus what is free after the
friction re-baseline: ≈ 18,560 at 250 lines, ≈ 18,610 at the 300-line ceiling, combined with the friction
re-baseline into one ask, with the two trims Nick may take instead (`check --trace` to `scripts/`, −53; the pnpm-12
hint, −29). T007 applies his ruling.

**Stop-before-over rule.** Every code row measures `src/dkify` before and after and writes both counts in its commit
message. It lands only if the total is at most the ruled `CORE_LINES` and its stage's running delta is at most the
stage's estimate above plus 20%; otherwise it records `<TID>-B001` in `memory/blockers.md` with both counts and stops.
No row except T007 edits `CORE_LINES` or `tests/acceptance/test_budgets.py`.

## Rollout

- **Stages and PRs.** S0 (this plan) → S1 spike and ask → Nick's ruling (T007) → S2 core → S3 catalog ∥ S4 proof →
  S5 modes and template → S6 docs. One PR per stage to Nick; Philipp opens each PR; nothing is pushed before that.
- **S3 ∥ S4.** They share no file (R10). After S2 merges, two worktrees branch from the S2 merge: `827-tag-catalog`
  carries S3 and a second branch (for example `827-tag-catalog-proof`) carries S4, each with its own PR. Whichever
  merges second merges `main` in and runs the full gate before its stage closes (#708). S5 starts from a `main` that
  has both.
- **823 visibility window.** D-20261022-public-readiness-plan forbids task or evidence commits between Nick's final
  visibility authorisation and the visibility action. Before each stage merge, ask Nick whether that window is near.
  `decisions.md`, `capabilities.toml`, `AGENTS.md` and `docs/development.md` are 823's files too: 827 appends to
  decisions.md only in T007 and T032 and rebases each PR the day it opens.
- **Compatibility.** No migration. A 3.10 config resolves exactly as before (no `use` = a local tag), except
  collision warnings; `check.pr_mode` defaults to `full`; TYPED copies keep running as local tags. The workflow templates are
  copied into a project once and are its own afterwards (`dkify sync` never rewrites `dk.yml`), so the new check step,
  cache and pins reach new projects only; UPGRADING gives existing projects the edit. UPGRADING (T031)
  sits as `### 3.11: the tag catalog, same-job proof and pull-request modes` above "### Next release: `dkify feature
  rename` carries its records", and `CHANGELOG.md` gains curated `## Unreleased` notes that `bump_version.py` opens
  the release with.
- **Release.** After S6, Nick runs `uv run scripts/bump_version.py minor --pr` → 3.11.0; `tag-version.yml` tags it and
  `release-image.yml` publishes the image. Philipp or the coordinator then hands the tag and sha to dk-os T030
  (dk-os#181) and the dk-alchemy-v3 lead (T021, dk-alchemy-v3#24). If N1 is accepted, 3.12.0 turns collisions into
  errors once both have adopted.
- **Reversal.** Revert the stage PRs in reverse order. Nothing persistent changes shape: envelopes live and die
  with a CI job, references are plain TOML a consumer can replace with a copy.

## Decisions

Ids reserved here; T007 appends the budget entry, T032 appends the rest to `.dk/memory/decisions.md`.

| # | Decision | Why | Alternatives rejected |
|---|---|---|---|
| D-20261023-catalog-one-packaged-file | Keep one packaged `share/data/tags.toml` with `major` and `params`; a meaning change is a new major beside the old | The catalog is read only from the build, so a reference's meaning and a proof both bind to the build; ~40 lines cheaper (R1) | Per-id files with `[stack.*]` sections (dk-alchemy-v3's proposed shape; offered as departures in `contracts/dkav3-deviations.md`) |
| D-20261023-catalog-placeholders | `{{name}}` only in command, file_exists, scope and proven_by; two built-ins | Regex and shell use single braces; a parameter can never change a grep (R2) | `{name}`, `$name`, a template engine |
| D-20261023-catalog-collisions-warn | 3.11 warns on a local tag under a catalog id; `override` with a reason silences it | A pin bump never turns a consumer red; N1 (refuse in 3.12) is Nick's | Refuse at once; silently prefer the catalog |
| D-20261023-proof-same-job | `proven_by` reuses only a same-job `dk.proof.v1` envelope bound to tree, checkset, build, workflow, run, job, runner, attempt and a JUnit report; any doubt runs the command; a missing declared test file FAILs | Reuse across jobs cannot be bound to what ran; JUnit only (N5) | Artifact-carried proof (crosses jobs, D067); Vitest JSON |
| D-20261023-check-mode-dkify-decides | `dkify check --changed --base` decides full/docs/affected; full by default, on any non-PR event, unresolvable base, force-full, deleted or renamed path, or error | One workflow step for every consumer (D064); every doubt checks more (R6) | A step condition in the template; treating a deleted path as changed |
| D-20261023-typed-redefined | TYPED@1 = strict typecheck + no explicit any, through two parameters, defined in S2; the annotation grep retires | Philipp's decision; S2 needs one real parameterised entry (R9) | Redefine in S3 (an intermediate main with a half-defined TYPED) |
| D-20261023-templates-pinned | Every `uses:` in the three shipped workflow templates pinned by commit | ACTPIN@1 must pass on what dkify renders (R13, #859's pinning half) | Pin only `github-ci.yml` |
| D-2026102x-core-budget-<n> | `CORE_LINES` as Nick rules on T006's measured ask | Budget authority is the owner's (D-20261018-core-budget-15000) | — (T007 records the ruling verbatim) |

## Estimates

Agent hours per stage on the row's lane, before gates and review; unverified. Gates add about 20 full verifies,
about 3 h of machine time run one at a time, and about 10 minutes of PR CI per stage.

| Stage | Rows | Lanes | Agent hours |
|---|---|---|---|
| S0 spec (this pass) | — | premium | 2 (done) |
| S1 spike and ask | T001–T004, T006 (T005 held) | fast ×2, mid ×3 | 4.5–6.5 |
| — Nick's ruling | T007 (held) | fast | 0.5 after the ruling |
| S2 catalog core | T008–T012 | mid ×5 | 8–11 |
| S3 catalog content | T013–T019 | mid ×6, fast ×1 (T018) | 11–15 |
| S4 proof reuse | T020–T024 | mid ×4, premium ×1 (T023) | 10–14 |
| S5 modes and template | T025–T030 | mid ×4, premium ×1 (T026), fast ×1 | 9–12 |
| S6 docs and proof | T031, T032 (+ T005 when allowed) | mid, fast | 2.5–3.5 (+1) |
| **Total** | 32 rows | | **≈ 48–64** |

Calendar: with S3 ∥ S4 in two worktrees, about 5–7 working days from the ruling to the release candidate, if Nick
reviews each stage PR within a day. His review latency and the ruling date are the unknowns that dominate.

## Risks

- **JUnit attribution varies by runner** (R3). Mitigation: T003 probes pytest 9.1.1 and vitest 5.0.5 before S4; the
  verifier keeps only the rules the probe shows; a runner that cannot be attributed never proves (its rules run).
  If vitest cannot surface an `afterAll` error, dk-os keeps its interim script for those tags.
- **`RUNNER_TEMP` lifetime unobserved** (R4). Mitigation: the verifier binds run, job, runner and attempt anyway;
  T004 records the source evidence; T005 observes it once Philipp allows the probe push.
- **Core budget.** ≈ 250 lines against ~40 free; competes with #740's 4.0 reduction. Mitigation: T002 measures
  first, one combined ask, the stop-before-over rule. If Nick also takes a trim, its row is added by `/dk-stage
  replan` after T007.
- **Self-test time** grows with 27 entries; the 2 s bound breaks mid-way through S3. Mitigation: each batch row
  re-measures and, only if the bound no longer holds, sets it to 2× the measured median with the numbers in its
  commit and `research/selftest-timing.md`; T018 sets the final bound (SC-009).
- **Hook latency.** Resolution runs on every edit. Mitigation: cached catalog, no printing; T002 measures p95 with 27
  entries; T032 runs the timing budgets.
- **Collision noise** for consumers that copied dictionary tags. Mitigation: warn-only in 3.11, one-line fix printed;
  UPGRADING explains `use` vs `override`.
- **dk-alchemy-v3 refuses the departures (N14).** Mitigation: +~40 lines and about a day in S2; the text to send is
  ready in `contracts/dkav3-deviations.md`. NODUP, GITOP and VERLOG meanings change only their S3 batch rows.
- **NOENV fixtures and ignore rules.** The repository ignores `.env`. Mitigation: `tag-tests/NOENV/.gitignore`
  re-includes them, the control's `.env` is force-added, content is `EXAMPLE=placeholder` (no secret shape); T013
  checks `git ls-files` lists them and the built wheel contains them.
- **823 overlap**: decisions.md and capabilities.toml appends, the visibility window, public history. Mitigation:
  appends confined to T007/T032/T031, rebase the day a PR opens, ask Nick before each merge, synthetic fixtures only.
- **A consumer runs `dkify check --changed` on a fork PR with no base sha.** Mitigation: unresolvable base is full.
- **Template sha pins go stale.** Mitigation: the version comment beside each sha; Dependabot or a later dkify bump
  updates them; ACTPIN@1 over the templates is a test.
