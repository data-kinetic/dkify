# Implementation Plan: 015-app-harness

**Branch**: `worktree-agent-a5863539641d02570` (spec kept on the current branch)
**Date**: 2026-09-27
**Spec**: [spec.md](spec.md) · **Amendments**: [amendments.md](amendments.md) (A001, A002 — both owner rulings) · **Research**: [research.md](research.md)
**Issue**: data-kinetic/dkify#439 · **Release**: 3.1 · **Pilot**: dk-data#371

## Summary

**Primary requirement**: an app repository declares `harness/<name>/harness.yaml`. dkify renders each skill to claude, codex and goose, records the renders under the manifest owner `app:<name>`, verifies them with `dkify harness verify`, and never writes under `harness/`.

**Technical approach**: add no new machinery where machinery already exists.

- App renders are ordinary `refresh.Artifact`s with owner `app:<name>`. They go through the same `classify` / `apply` / `reconcile_dropped` table as core and pack renders, which gives hash provenance, `--check`, `--force` backups and pruning for free.
- The new code covers:
  1. a read-only `app_harness` package: discovery, validation, plan building and verify;
  2. an `app` source in the command-body resolver;
  3. a block-before-write step in `init` and `upgrade`;
  4. one named exception in `reconcile_dropped` for vanished `app:` owners;
  5. a read-only command registry and a `command_id(value, registry)` resolver, so ownership comes from the registry and app IDs never reach `normalize_command`;
  6. app commands on the one local invocation path (`runtime.invoke`), which is how an app run enters the ledger;
  7. withhold and refuse paths at the three wire edges (sync, telemetry, dispatch), under one named refusal, `app-command-local-only`;
  8. a context-block section;
  9. the migration of dotted pack command IDs to dashes, per manifest row, in `upgrade`.
- Amendment A001 (owner ruling): the command ID is `dataset-onboard` everywhere it is stored, shown or typed. There is no dotted ID.
- Amendment A002 (owner ruling): DK-OS v3 supersedes Carbon. App runs stay local; the DK-OS handoff is deferred until after spec 016, and nothing here integrates with a control plane.

## Technical Context

| Dimension | Value |
|---|---|
| Language/Version | Python ≥3.11 (CI 3.11, 3.13 and 3.14) |
| Primary Dependencies | Typer, Rich, PyYAML, `packaging>=24` (all existing). **No new dependencies.** |
| Storage | The filesystem (renders and `.dk/manifest.json`) and the project SQLite ledger (`.dk/dkify.sqlite`), both existing |
| Testing Framework | pytest ≥8, CliRunner black-box, the `scaffold_factory` fixture, and `jsonschema` (dev-only) for dual validation |
| Target Platform | macOS and Linux developer machines and CI runners |
| Project Type | CLI (`dkify`) that scaffolds other repositories |
| Performance Goals | Discovery, validation and the registry build add less than 50 ms to `upgrade --check` for a 4-skill harness, because they only read files. Verify is bounded by the CLI's `--describe` call (60-second timeout). |
| Constraints | Nothing is written under `harness/`. `upgrade --check` stays pure. Four frozen schemas stay byte-identical. Output with no `harness/` is byte-identical to 3.0.0rc2. The harness CLI is never imported and never run by dkify's interpreter. |
| Scale/Scope | 1 to 5 harnesses per repository, each with up to about 20 skills, rendered to 3 agents. The pilot is 1 harness with 4 skills, giving 12 renders. |

## Constitution Check

`.dk/memory/constitution.md` is absent, so this check uses `.dk/memory/principles.md` and the active tags.

| Gate | Status | Notes |
|---|---|---|
| Simple: no speculative code | PASS | The reserved fields (`lane`, `worktree_setup`, `requires.plugins`, `gates`) are only validated. There are no marketplaces, locks or plugin resolution (spec 016). The registry's open owner kinds are one `register()` call, not a plugin mechanism. |
| Complete: every FR is mapped to a component and a test | PASS | See the traceability table below. |
| Never silently replace user work | PASS | Everything goes through the `classify` table. Removal is hash-gated per render. `--force` backs up first. |
| An omitted plan is not a removal plan (lesson, 2026-09-12) | PASS | The only exception is `reconcile_owners`, built only from `app:` owners whose `harness.yaml` is gone (R4). The pack-ID migration decides per manifest row and hash, never from an omitted plan (R12). |
| Golden capture needs behavioural gates (lesson, 2026-09-26) | PASS | The SC-006 test asserts that `upgrade --check` exits 0 before goldens are compared. |
| A probe's silence is not a pass (lesson, 2026-09-27) | PASS | The describe call checks the return code before it parses stdout (R9). |
| `[NOLOG]` | PASS | The CLI's stderr excerpt passes through `redact()` before it is printed. |
| `[FROZN]` (new) | PASS | There are no edits to the four frozen schema files. The tag check runs `git diff` against `v3.0.0rc2`. |

## Project Structure

```
src/dkify/
├── app_harness/                 # NEW: read-only; imports no scaffold writers
│   ├── __init__.py              # public API: discover, validate_all, build_app_plan, collisions
│   ├── model.py                 # AppHarness, Skill, HarnessCli, HarnessError (frozen dataclasses)
│   ├── validate.py              # constants (keys, NAME, RESERVED, CI_SKIP_TOKENS) + collect-all validator + requires check
│   ├── discover.py              # harness/*/harness.yaml → parsed AppHarness | errors; vanished app: owners
│   ├── plan.py                  # build_app_plan(root, harnesses, agents) → list[Artifact]; collisions(); override warnings
│   └── verify.py                # checks a–e, describe subprocess, Q4 token matcher, VerifyReport
├── harness_cli.py               # NEW: typer group `harness`, command `verify` (exit 0/1/2)
├── command_registry.py          # NEW: Owner, Registry.build/register/resolve (core, pack, app; 016 adds plugin)
├── command_names.py             # + command_id(value, registry); normalize_command unchanged
├── command_bodies.py            # + app_body(); Resolved.source gains 'app'; select()/body() refuse app IDs
├── cli.py                       # register `harness` group
├── runs_cli.py                  # + `runs list [--command] [--json]`; submit refuses app IDs; sync prints withheld
├── operational_sync.py          # withhold app runs; sync() returns withheld count
├── telemetry/exporter.py        # skip + count app runs
├── execution/contract.py        # _admit: named refusal app-command-local-only
├── store/runs.py, ledger/store.py, pipeline/{auto,clarification}.py
│                                # canonical_name → command_id at the R5 sites; alias-aware latest()
├── routing.py, tags/model.py     # _canonical / _command_matches resolve through the registry (R5)
├── runtime/invoke.py            # build(): registry resolve, app_body, no profile admission for app IDs (FR-035)
├── agents/goose.py              # render_command(..., escape_body_braces=) for app bodies (R13)
├── config/types.py              # CommandId accepts app IDs verbatim
├── commands.py                  # resolve(): profile_overrides skip app IDs with a warning
├── packs/__init__.py            # add_pack: stderr "packs are deprecated … removed in 4.0"
├── packs/validate.py            # command names must start "<slug>-"; dotted names rejected with a hint
├── config/migrate.py            # normalize_command_ids: registry pack aliases (cap.setup → cap-setup)
├── schemas/__init__.py          # + app_harness_schema(), app_harness_cli_schema() in EXPORTS
└── scaffold/
    ├── refresh.py               # Artifact.source_sha256; _record writes it; reconcile_dropped(reconcile_owners=)
    ├── upgrade_steps.py         # new steps `app_harnesses` (after preflight) and `pack_command_ids`;
    │                            # core_plan appends app plan; reconcile_dropped passes vanished owners
    ├── init_steps.py            # new step `app_harnesses` after resolve_packs; agent_surfaces applies app artifacts
    └── context.py               # `## App commands` section (only when harnesses exist)
templates/packs/*/               # every command renamed <slug>.<cmd> → <slug>-<cmd> (pack.yaml, commands/*.md, cross-references)
schemas/
├── dk.app-harness.v1.json       # NEW (generated)
├── dk.app-harness-cli.v1.json   # NEW (generated)
└── dk.pack.v1.json              # regenerated: only the command `name` description text changes
tests/
├── app_harness_fixtures.py      # make_harness() helper
├── test_app_harness_validate.py # FR-001–008, US-5, FR-021 (both validators)
├── command_registry tests       # tests/test_command_registry.py: FR-009, FR-031, FR-032
├── test_app_harness_render.py   # US-1, FR-010–016, SC-001/002, dashed paths, goose brace escaping, determinism
├── test_app_harness_upgrade.py  # US-2, US-4, FR-017–020, SC-003/004, --check purity, --packs inclusion
├── test_app_harness_verify.py   # US-3, FR-023–027 (fake CLI scripts: ok, missing cmd, bad JSON, hang, exit 3)
├── test_app_harness_readonly.py # FR-014: tree hash of harness/ unchanged across init/upgrade/check/verify  [NOHRN]
├── test_app_harness_ledger.py   # US-7, FR-028/029/035, SC-009
├── test_pack_command_migration.py # US-10, FR-033/034, SC-010 (rc1 fixture + pack-cap-3.0.0rc2 overlay)
├── test_app_harness_context.py  # US-8, FR-022
├── test_frozen_contracts.py     # SC-007 sha256 pins  [FROZN]
└── test_pack_deprecation.py     # US-9, FR-030
docs/ (existing)                 # harness authoring guide page + docs/releases-3.1.md (the repo has no CHANGELOG.md)
```

## Components and Dependencies

Build order follows the dependency order. Each numbered component depends only on the components above it.

1. **Command registry** (no dependencies): `command_registry.py` with `Owner`, `Registry.build`, `register` and `resolve` (research R11), and `command_names.command_id(value, registry)`. `normalize_command` and its fixtures are unchanged. Owner kinds are open so spec 016 can register `plugin:<name>`.
2. **`app_harness.model` and `validate`** (depends on 1): the dataclasses, the constants, a collect-all validator, the `requires` check (`SpecifierSet`), path containment (`resolve()` plus `is_relative_to`), and parsing `description` from the frontmatter.
3. **Exported schemas** (depends on 2): `app_harness_schema()` and `app_harness_cli_schema()` are built from the validator's constants and registered in `EXPORTS`. The two files are regenerated, and the drift test covers them.
4. **`command_bodies.app_body`** (depends on 1 and 2): the `app` provenance. `select()` and `body()` guard against app IDs.
5. **`refresh` changes** (no dependencies): `Artifact.source_sha256`, `_record` writing it, and the `reconcile_dropped(reconcile_owners=)` parameter.
6. **`app_harness.discover` and `plan`** (depends on 2, 4 and 5):
   - `discover(root)` returns `(harnesses, errors)`.
   - `vanished_owners(manifest, root)` lists `app:` owners whose `harness.yaml` is gone.
   - `build_app_plan(root, harnesses, agents)` emits one Artifact per skill per agent, in sorted order.
   - `collisions(app_plan, manifest, registry, other_plan_paths)` reports:
     - a render path owned by another owner;
     - an ID coincidence between harnesses (`data` + `set-onboard` against `data-set` + `onboard`);
     - a harness name that equals an installed pack slug or a core verb, and an ID that equals a core bare alias.
   - `override_warnings(root, harnesses)` lists override files that will be ignored.
7. **Upgrade and init integration** (depends on 6):
   - The `app_harnesses` step validates, plans and checks collisions, and on any error prints every error and raises `Exit(1)`. It stores `ctx.app_plan` and `ctx.vanished`.
   - `core_plan` appends `ctx.app_plan` whatever `--packs` says, and re-checks collisions against the pack plan built in that step.
   - `reconcile_dropped` receives `reconcile_owners=ctx.vanished`, plus the owners of harnesses with zero skills.
   - Init: `agent_surfaces` applies `ctx.app_plan`, and `record_manifest` records it.
8. **Context section** (depends on 6): `render_generated_block` gains `## App commands` when `project_root` has valid harnesses.
9. **Verify** (depends on 6): checks a to e, the describe subprocess, the token matcher, reports, and `harness_cli`.
10. **Ledger, invocation, sync and dispatch** (depends on 1 and 4): the R5 and R6 sites, `runtime.invoke` accepting registered app IDs (FR-035), alias-aware ledger queries, and `runs list`.
11. **Pack deprecation** (no dependencies): the warning in `add_pack`.
12. **Pack command ID migration** (depends on 1 and 5): rename the wheel's pack commands and the validator rule, the per-row `pack_command_ids` upgrade step, and the config alias rewrite (research R12).
13. **goose brace escaping** (no dependencies): the `escape_body_braces` keyword (research R13), used by component 6.
14. **Docs and release notes** (depends on everything above): a harness authoring page (dashed IDs, the pre-release note, the CI snippet) and `docs/releases-3.1.md`.

Components 1, 5, 11 and 13 can run in parallel. The critical path is 1 → 2 → 4 → 6 → 7 → 9.

## Traceability

| Requirement | Component | Test file |
|---|---|---|
| FR-001–005, FR-021 | 2, 3 | `test_app_harness_validate.py` |
| FR-006–008, US-5, A001 grammar | 2, 6 | `test_app_harness_validate.py`, `test_app_harness_upgrade.py` (collisions refused before write) |
| FR-009, FR-031, FR-032 | 1 | `test_command_registry.py` |
| FR-028, FR-035 | 10 | `test_app_harness_ledger.py` |
| FR-033, FR-034, US-10, SC-010 | 12 | `test_pack_command_migration.py`, `test_pack_schema.py` |
| FR-010–013, FR-015–016, SC-001/002 | 4, 5, 6, 7, 13 | `test_app_harness_render.py` |
| FR-014 | all | `test_app_harness_readonly.py` |
| FR-017–020, SC-003/004, US-2, US-4 | 5, 7 | `test_app_harness_upgrade.py` |
| FR-022, US-8 | 8 | `test_app_harness_context.py` |
| FR-023–027, US-3 | 9 | `test_app_harness_verify.py` |
| FR-029, SC-007 | 10 | `test_app_harness_ledger.py`, `test_frozen_contracts.py` |
| FR-030, US-9 | 11 | `test_pack_deprecation.py` |
| SC-006 | 7, 8 | existing goldens (`tests/golden/init/*`, `tests/golden/upgrade/*`) re-run **unchanged**, with CHECK exit 0 asserted first |
| SC-008 | pilot | dk-data#371 CI (external) |
| SC-009 | 10 | `test_app_harness_ledger.py` (`runs list --command dataset-onboard`) |

## Testing Strategy

- **Black-box first**: every user-story scenario is a CliRunner test on a `scaffold_factory(agents=("claude","codex","goose"))` project with a `make_harness()` fixture. Each test asserts exit codes, the named paths in the output, manifest rows, and a before-and-after file-tree hash (to prove writes-nothing).
- **Dual validation**: each valid and invalid `harness.yaml` fixture runs through both the hand-rolled validator and `jsonschema` against the exported file, and the two must agree (pack precedent).
- **Fake CLIs for verify**: small executable Python scripts in `tmp_path`, run with `sys.executable` as a declared argv, with these behaviours: a well-formed describe, a missing command, non-JSON output, `sleep` (with the timeout monkeypatched to 1 second), exit 3 with stderr, and an argv that does not exist.
- **Regression gates**:
  - The existing init and upgrade goldens must pass byte-identically.
  - `test_every_step_writes_nothing_when_dry` must cover the new step.
  - `test_init_steps_are_named_and_ordered` must be updated for the new step name.
  - `test_upgrade_preserves_installed_pack_commands` must still pass, showing the pack rule is intact.
- **Registry**: table tests for every FR-031 resolution row, the open owner kinds (a test registers a `plugin:x` owner and resolves it without code change), and every FR-032 refusal.
- **Migration**: the rc1 fixture plus a `pack add cap` overlay captured with 3.0.0rc2, run through `upgrade --check` (non-zero, writes nothing), `upgrade` (pristine renamed, edited kept) and `upgrade --check` again (exit 0).
- **Ledger**: a real `Ledger.save()` of an app run made through `runtime.invoke` with a fake agent, followed by `index()`, `latest(command=...)`, `runs list --command`, `auto`/`conductor` status reads, and `operational_sync.enqueue` (withheld). The `normalize_command` spy asserts it was never called with the app ID.
- **Tags**: `[FROZN]` is enforced by `dkify tag check`. `[NOHRN]` is activated in the same task that adds `test_app_harness_readonly.py`.

## Deployment

- The feature ships in dkify 3.1.0 (3.1.0rc1 first). Projects without `harness/` and without packs see no change (SC-006), and the manifest schema stays at 1.
- Projects with an installed pack get one migration on their first 3.1 `upgrade`: dotted pack renders become dashed (US-10). `upgrade --check` reports it first, so CI shows the pending rename before anyone runs it.
- Release notes (`docs/releases-3.1.md`): "App harnesses", "`dkify harness verify`", "`dkify runs list`", "command IDs are dashed everywhere; dotted pack commands migrate", "packs are deprecated (removal in 4.0)".
- The pilot follows the 3.1.0rc1 release. dk-data pins `>=3.1.0rc1,<4`, commits its renders, and adds `dkify harness verify` to its `unit` job (SC-008).

## Phase 0: Research

The research is complete; see [research.md](research.md). Topics R1 to R13 are resolved, and no `[NEEDS RESEARCH]` item remains.

## Phase 1: Design

- [data-model.md](data-model.md): the entities, the grammar, and the render state-transition table.
- [contracts/dk.app-harness.v1.md](contracts/dk.app-harness.v1.md): the `harness.yaml` schema.
- [contracts/dk.app-harness-cli.v1.md](contracts/dk.app-harness-cli.v1.md): the describe and exit-code contract.
- [contracts/harness-verify-cli.md](contracts/harness-verify-cli.md): the `dkify harness verify` surface.
- [contracts/ledger-app-command-ids.md](contracts/ledger-app-command-ids.md): how app IDs are treated on each surface.
- [quickstart.md](quickstart.md): the contributor guide and pilot adoption.

## Complexity Tracking

| Area | Deviation | Justification | Approved By |
|---|---|---|---|
| Dashed command IDs | A001: one dashed ID everywhere, resolved by registry; dotted pack IDs migrate | Codex cannot explicitly invoke a dotted skill, goose bare-name lookup rejects it, and the Agent Skills standard forbids it (R1) | Owner ruling, 2026-09-27 (D028) |
| No control-plane handoff | A002: app runs stay local, withheld under `app-command-local-only` | DK-OS v3 supersedes Carbon; its handoff is deferred until after spec 016 | Owner ruling, 2026-09-27 |
| New `dkify runs list` | A small CLI addition the spec implies but does not list as a component | SC-009 names `dkify runs` listing and filtering, and no local listing exists (R5) | Autonomous (D029) |
| goose `escape_body_braces` | One keyword on an existing renderer | An app body is not dkify's text and must reach the agent byte-exact (R13) | Autonomous (D032) |
| `reconcile_dropped` exception | Reconciles an owner that is absent from the plan | FR-019 sanctions it. It is limited to `app:` owners whose `harness.yaml` is gone. | Spec (FR-019) |
