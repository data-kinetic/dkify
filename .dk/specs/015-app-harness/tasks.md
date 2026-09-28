# Task Breakdown: 015-app-harness

**Branch**: `worktree-agent-a5863539641d02570`
**Spec**: [spec.md](spec.md) · **Amendments**: [amendments.md](amendments.md) (A001, A002, A004 — owner rulings; A003 — Stage 1 review)
**Plan**: [plan.md](plan.md) · **Research**: [research.md](research.md) · **Data model**: [data-model.md](data-model.md)

## Task Format

```
- [ ] [ID] [P?] [Story?] [needs:IDs?] [kind:?] [intent:change|verify] Description — `file/path.ext`
```

`[P]` means the row shares no declared file with any row that has not finished, and every task in its `needs:` is done. The machine reads `[needs:]` and the backtick paths. The prose sections at the end are for humans.

A001 applies throughout: the **command ID** is `<name>-<verb>` (`dataset-onboard`) everywhere dkify stores, displays or renders it, and it is also what the user types. No dotted command ID exists. Ownership of an ID comes from the command registry, never from its shape. A002 applies throughout: app runs stay local, withheld and refused under the named refusal `app-command-local-only`; there is no control-plane integration (the DK-OS handoff is deferred until after spec 016).

## Phase 1 — Setup

*Test scaffolding that later rows share. It runs first, and both rows are independent.*

- [x] T001 [P] [kind:test] Add the `make_harness(root, name, skills=..., cli=..., rules=..., extra=...)` fixture helper. It writes `harness/<name>/harness.yaml` and one `skills/<verb>/SKILL.md` per skill, with a `description` frontmatter by default, and can take extra frontmatter keys, sibling files, a `rules` file, a symlink escape, and a fake CLI script run with `sys.executable`. Every 015 test builds its input through this helper. — `tests/app_harness_fixtures.py`
- [x] T002 [P] [kind:test] Pin the four frozen wire contracts (`dk.execution.v2`, `dk.run.sync.v2`, `dk.run.v2`, `dk.routing.v1`) by sha256, taking the digests from `v3.0.0rc2`. Clones without tags still gate SC-007 / FR-029 this way. Annotate the file with `[FROZN]`. — `tests/test_frozen_contracts.py`

## Phase 2 — Foundational

*The pure building blocks every story needs. Nothing in this phase touches `init` or `upgrade`, so a regression here cannot reach a user project.*

- [x] T003 [P] Add the command registry (research R11): `command_registry.py` with `Owner(kind, name)` (open kinds; 3.1 registers `core`, `pack`, `app`), `Registry.register(owner, ids, aliases=())`, which refuses a namespace or ID another owner holds, and `Registry.resolve(value) -> Resolution(id, owner, via)` in the FR-031 order. `Registry.core_and_packs(root, templates_dir)` registers the core catalog (namespace `dk`) and every installed pack's commands, each with its legacy dotted alias (`cap.setup` → `cap-setup`). Add `command_names.command_id(value, registry)`. `normalize_command` and `schemas/command-normalization.fixtures.json` stay unchanged. Tests, one per FR-031 row: `dk-plan`, `dk.plan` and `plan` resolve to core; a registered `dataset-onboard` is verbatim `app:dataset`; `cap.setup` resolves to `cap-setup` via alias; an unregistered `dataset-onboard` is unknown; a test registers a `plugin:x` owner and resolves `x-y` with no code change (the 016 extension point); `register` refuses a second owner of a namespace or an ID (FR-009, FR-031, FR-032). — `src/dkify/command_registry.py`, `src/dkify/command_names.py`, `tests/test_command_registry.py`
- [x] T004 [P] Refresh plumbing:
  - `refresh.Artifact` gains `source_sha256: str | None = None`, and `_record` copies it into `Entry.source_sha256`. It stays `None` for core and pack artifacts, so their manifest bytes are unchanged.
  - `reconcile_dropped` gains a keyword-only `reconcile_owners: frozenset[str] = frozenset()`, merged into `planned_owners`.
  - Tests: a pristine row of an owner in `reconcile_owners` is pruned; an edited one is kept as `Orphan(action="kept")`; a `pack:` owner that is absent from the plan is still skipped (the 2026-09-12 rule); core rows record no `source_sha256` key.

  (FR-013, FR-018, FR-019, R4) — `src/dkify/scaffold/refresh.py`, `tests/test_upgrade_refresh.py`
- [x] T005 [needs:T001,T003] Create the read-only `app_harness` package with `model.py` and `validate.py`:
  - `model.py`: the frozen dataclasses `AppHarness`, `Skill`, `HarnessCli` and `HarnessError`.
  - `validate.py`: the constants (top-level and skill key sets, `NAME`, `RESERVED` = `dk`, `dk-*`, every core verb from the catalog, plane, hubspot, google, slack, plaid, `CLI_CONTRACT`, `CI_SKIP_TOKENS`, `CI_SKIP_LINE`), a collect-all validator, and the `requires.dkify` check (`SpecifierSet(...).contains(Version(__version__))` with default pre-release handling).
  - The validator checks: the name equals the directory name; each path resolves inside the harness (absolute paths, `..` and symlink escapes are rejected via `resolve()` + `is_relative_to`); a non-empty frontmatter `description`; no duplicate verb; a command ID `<name>-<verb>` of at most 64 characters that is not a core verb; reserved `lane` and `worktree_setup` are accepted and ignored; any other unknown key is an error.
  - The package imports no scaffold writer.
  - Tests: one per FR-001–008 and FR-021 rule, the US-5 edge cases, and US-6 (`3.1.0rc1` against `>=3.1`), each asserting that every error is collected, not just the first.

  — `src/dkify/app_harness/__init__.py`, `src/dkify/app_harness/model.py`, `src/dkify/app_harness/validate.py`, `tests/test_app_harness_validate.py`
- [x] T006 [needs:T005] Export `app_harness_schema()` and `app_harness_cli_schema()`, built from `validate.py`'s constants, and register them in `EXPORTS` as `dk.app-harness.v1` and `dk.app-harness-cli.v1`. Regenerate both files with `python -m dkify.schemas`. Add dual validation: every valid and invalid fixture from T005 runs through the hand validator and through `jsonschema` against the exported file, and the two must agree. The drift test in `test_schemas.py` covers both new files (FR-001, FR-002, R8). — `src/dkify/schemas/__init__.py`, `schemas/dk.app-harness.v1.json`, `schemas/dk.app-harness-cli.v1.json`, `tests/test_schemas.py`, `tests/test_app_harness_validate.py`
- [x] T007 [needs:T003,T005] Add `command_bodies.app_body(project_root, skill) -> Resolved` with `source="app"`, and widen `Resolved.source` to include `'app'`. `select()` and `body()` take the registry and raise `ValueError("app command: resolve with app_body")` on an ID the registry owns as `app:<name>`, before calling `canonical_name`. There is no override candidate. Tests: the `app` provenance, `sha256` equal to the SKILL.md bytes, core IDs resolving exactly as before, and `dataset-onboard` never reaching `normalize_command` (FR-009, FR-012, R2). — `src/dkify/command_bodies.py`, `tests/test_command_resolve.py`
- [x] T008 [needs:T004,T005,T007,T029] Add `app_harness.discover` and `app_harness.plan`:
  - `discover(root)` returns `(harnesses, errors)`. Only a direct `harness/*/harness.yaml` counts.
  - `vanished_owners(manifest, root)` lists the `app:` owners whose `harness.yaml` is gone.
  - `register(registry, harnesses)` registers every valid harness as owner `app:<name>` with its IDs; `Registry.build(root)` = core and packs (T003) plus this. An invalid harness is not registered.
  - `build_app_plan(root, harnesses, agents)` emits one `refresh.Artifact` per skill per agent, in sorted order, with owner `app:<name>`, `source`=repo-relative, `source_sha256`, `rel = command_path(root, command_id)`, and the render from `INTEGRATIONS[agent]().render_command(command_id, description, body)`, exactly the call `artifacts.build_pack_plan` makes (research R13). For goose it passes `escape_body_braces=True` (T029). The body has its frontmatter stripped, and every key except `description` is dropped.
  - `collisions(app_plan, manifest, registry, other_plan_paths)` names both owners. It covers a path owned by core, a pack or another harness; an ID coincidence between harnesses (`data` + `set-onboard` against `data-set` + `onboard`); a harness name equal to an installed pack slug or a core verb; and an ID equal to a core bare alias.
  - `override_warnings(root, harnesses)` lists the `.dk/overrides/commands/<name>-<verb>.md` files that will be ignored.
  - Export the public API from `__init__`.
  - Tests: sorted, deterministic output; frontmatter keys dropped; sibling files never read; a single-agent plan; the no-`cli` harness; each collision kind; a goose render of a body containing `$ARGUMENTS`, `{{ table }}` and `{% raw %}` loads as YAML and carries the body text byte-exact with only `$ARGUMENTS` substituted (FR-008, FR-010–013, FR-015, FR-016).

  — `src/dkify/app_harness/__init__.py`, `src/dkify/app_harness/discover.py`, `src/dkify/app_harness/plan.py`, `tests/test_app_harness_render.py`
- [x] T029 [P] Add the keyword `escape_body_braces: bool = False` to goose's `render_command` (research R13). When true, the body's own `{` and `}` are escaped as `literal_body` does, then `$ARGUMENTS` is substituted with the `arguments` parameter and the reporting block is appended as on the default path. Tests: default-path renders of every core command are byte-identical before and after; with the keyword, a body containing `{{ x }}`, `{% if %}` and `$ARGUMENTS` renders to YAML whose decoded instructions equal the body with only `$ARGUMENTS` replaced (FR-011). — `src/dkify/agents/goose.py`, `tests/test_goose.py`
## Phase 3 — US-1: Render an app harness to every agent (P1)

*The MVP. After this phase, `dkify init` and `dkify upgrade` render a harness and record it.*

- [x] T009 [US1] [needs:T008] Add the upgrade step `app_harnesses`, directly after `preflight`:
  - It discovers and validates every harness, checks `requires`, builds the app plan, and checks collisions against manifest rows and the planned core paths (`command_path(root, name)` for the catalog × agents).
  - On any error it prints every error and raises `typer.Exit(1)`, under `--check` too.
  - It prints the override warnings (FR-012), under `--check` too, and stores `ctx.app_plan`, `ctx.registry` and `ctx.vanished` (the vanished owners plus the owners of zero-skill harnesses).
  - `core_plan` appends `ctx.app_plan` whatever `--packs` says, and re-checks collisions against the pack plan it built before `apply_plan`.
  - `reconcile_dropped` receives `reconcile_owners=ctx.vanished`.
  - `test_every_step_writes_nothing_when_dry` covers the new step.
  - Test: an `.dk/overrides/commands/dataset-onboard.md` file is ignored, the render still comes from SKILL.md, and `upgrade` and `upgrade --check` each print a warning naming the file.

  (FR-010, FR-012, FR-017–020, R3, R4) — `src/dkify/scaffold/upgrade_steps.py`, `tests/test_upgrade_steps.py`, `tests/test_app_harness_upgrade.py`
- [x] T010 [P] [US1] [needs:T008] Add the init step `app_harnesses`, directly after `resolve_packs` and before `interactive_walk` and `write_config`. It uses the same validate, requires, plan and collision block as T009, prints the same override warnings, and exits 1 before any write. `agent_surfaces` applies `ctx.app_plan`, and `record_manifest` records it. Update the exact step order in `test_init_steps_are_named_and_ordered`. Tests: `dkify init` on a project with `harness/dataset` renders 12 files and records 12 `app:dataset` rows; `init` with an override file for `dataset-onboard` prints the warning; `init` with `requires.dkify` unmet (version monkeypatched to `3.0.2`) exits 1, names the harness, range and version, and writes nothing (FR-010, FR-012, FR-020, FR-021). — `src/dkify/scaffold/init_steps.py`, `tests/test_init_steps.py`, `tests/test_app_harness_render.py`
- [x] T011 [US1] [needs:T009,T010] [kind:test] Black-box US-1 through CliRunner on `scaffold_factory(agents=("claude","codex","goose"))` with the 4-skill pilot harness:
  - One `upgrade` gives exactly 12 renders at `.claude/skills/dataset-<verb>/SKILL.md`, `.codex/skills/dataset-<verb>/SKILL.md` and `.goose/recipes/dataset-<verb>.yaml`, and 12 rows with owner `app:dataset`, a repo-relative `source` and a non-empty `source_sha256` (SC-001). No rendered path or frontmatter contains a dotted command ID.
  - A second `upgrade` changes 0 files, and `upgrade --check` exits 0 (SC-002).
  - Claude and codex frontmatter holds only `name`+`description`, and `name` is the command ID (`dataset-onboard`).
  - A single-agent project gets only its own renders.
  - The render bytes are identical across two fresh projects (FR-016).

  — `tests/test_app_harness_render.py`
- [x] T012 [US1] [needs:T009,T010] [intent:verify] SC-006 regression gate. For projects with no `harness/`, assert that `upgrade --check` exits 0 **before** any golden comparison (lesson, 2026-09-26). Then re-run the existing init and upgrade goldens and confirm they pass **unchanged**, with no golden file regenerated. Evidence: the pytest output of both step suites and `git diff --quiet -- tests/golden`. — `tests/test_init_steps.py`, `tests/test_upgrade_steps.py`

## Phase 4 — US-2: Detect a stale render in CI (P1)

- [x] T013 [US2] [needs:T009] [kind:test] Stale detection:
  - Edit `harness/dataset/skills/onboard/SKILL.md`. `upgrade --check` exits non-zero, names exactly the 3 `dataset-onboard` renders and writes nothing (tree hash unchanged). `upgrade` then rewrites them, and `--check` exits 0 (SC-003, FR-017).
  - A hand-edited render is reported as locally modified and kept.
  - Changing only `version` in `harness.yaml` reports nothing stale.

  — `tests/test_app_harness_upgrade.py`

## Phase 5 — US-3: Verify a harness in the app's CI (P1)

- [x] T014 [US3] [needs:T008] Add `app_harness.verify` with checks a–e:
  - (a) schema, FR-003–008, and collisions.
  - (b) `requires`.
  - (c) `refresh.classify` scoped to `app:<name>`, where only `UPTODATE` passes (Q1).
  - (d) the describe subprocess and the Q4 token matcher.
  - (e) the `CI_SKIP_TOKENS`/`CI_SKIP_LINE` scan, case-insensitive.

  The describe subprocess runs `subprocess.run(cli.command + ["--describe","--json"], cwd=root, stdin=DEVNULL, capture_output=True, timeout=60)`. `VIRTUAL_ENV` and the bin directory of `.dk/.venv` are removed from its env. Its return code is checked before stdout is parsed. On timeout, the process group is killed. Failures report the exit code and the first 20 lines (at most 2,000 characters) of stderr through `redact()` `[NOLOG]`.

  Verify builds `VerifyReport`/`Check` and reports every failing check. Tests use fake CLIs for: ok, a missing command, a multi-word longest-prefix match, `--help` naming nothing, non-JSON output, a wrong `contract`, exit 3 with stderr, a nonexistent argv, and a hang with the timeout monkeypatched to 1 second. Further tests: a `[Skip CI]` render, a `skip-checks: true` line, and n/a on a harness with no `cli` block (FR-023–027, R9).

  — `src/dkify/app_harness/verify.py`, `tests/test_app_harness_verify.py`
- [x] T015 [US3] [needs:T014] Add the `dkify harness verify [NAME] [--json]` typer group and register it in `cli.py`:
  - With no `NAME`, it verifies every discovered harness plus every vanished `app:` owner, where only check (c) applies.
  - Exit codes: `2` for an unknown name, no `.dk/`, or a corrupt or future manifest; `1` for any fail; `0` otherwise.
  - Human output has one line per check and a closing `N of M checks failed` line. `--json` prints `{"schema": "dk.harness-verify.v1", "harnesses": [...]}`.
  - Black-box tests: every exit code, the vanished-owner path, and the tree byte-identical before and after (FR-023, FR-026).

  — `src/dkify/harness_cli.py`, `src/dkify/cli.py`, `tests/test_app_harness_verify.py`

## Phase 6 — US-4: Remove a skill or a whole harness safely (P2)

- [x] T016 [US4] [needs:T013] [kind:test] Removal and blocking through `upgrade`:
  - Removing `retire` from `harness.yaml` deletes its pristine renders and rows, and an edited one is kept and reported (FR-018).
  - Deleting `harness.yaml` prunes 100% of the pristine `app:dataset` renders and keeps and reports 100% of the edited ones with their rows (FR-019, SC-004).
  - `upgrade --check` after the delete reports the would-be prunes, exits non-zero and writes nothing.
  - An invalid `harness.yaml` exits 1 with its errors and changes 0 files of any owner (tree hash plus manifest bytes) (FR-020).
  - `upgrade --packs <slug>` still includes the app plan, so no app owner is treated as omitted.
  - A zero-skill harness blocks the run, and its existing renders are kept (amendment A004).

  — `tests/test_app_harness_upgrade.py`

## Phase 7 — US-5: Keep command namespaces unambiguous (P2)

- [x] T017 [US5] [needs:T016] [kind:test] SC-005, one test per case, each run through both `init` and `upgrade`, asserting that the command refuses before writing (tree hash unchanged) and names the reserved namespace or both owners:
  - the harness names `dk`, `dk-foo` and `plane`, and each of `hubspot`, `google`, `slack` and `plaid`;
  - the harness names `plan` and `specify` (core verbs, so the bare aliases stay unambiguous), and an ID equal to a core bare alias (a catalog fixture with a hyphenated core verb, since none exists today);
  - a render path already owned by a core row, by an installed pack's row, and by another harness;
  - ID coincidence (`data`/`set-onboard` against `data-set`/`onboard`);
  - a harness name equal to an installed pack slug;
  - a hand-made file with no owner at a render path, which is classified `untracked`, kept, counted as drift, and replaced only by `--force` after a backup (Q2).

  — `tests/test_app_harness_upgrade.py`

## Phase 8 — US-6: Enforce the dkify version a harness requires (P2)

- [x] T018 [US6] [needs:T015,T017] [kind:test] Monkeypatch `dkify.__version__` to `3.0.2` with `requires.dkify: ">=3.1,<4"`. `upgrade`, `upgrade --check` and `harness verify` each exit non-zero (`init` is covered in T010), name the harness, its range and the running version, and write, prune and re-record nothing. `3.1.0rc1` fails `>=3.1` and passes `>=3.1.0rc1` (FR-021). — `tests/test_app_harness_upgrade.py`, `tests/test_app_harness_verify.py`

## Phase 9 — US-7: Record app command runs in the local ledger (P2)

*This phase depends only on T003, so it can run alongside Phases 3–8.*

- [x] T019 [P] [US7] [needs:T003] Replace `canonical_name` and `normalize_command` with `command_id(value, registry)` at every ledger and pipeline site that R5 lists:
  - `store/runs.py`: `_normalized`, `upsert_run`, `index_rows` and `upsert_payload`;
  - `ledger/store.py`: `latest(command=)`, which matches the resolved ID and every alias the registry maps to it;
  - `pipeline/auto.py`: every call site;
  - `pipeline/clarification.py`;
  - the four sites that would silently rewrite a dashed app ID to `dk-<id>` (R5): `routing._canonical`, `tags/model._command_matches` and `config/migrate.normalize_command_ids` resolve through the registry and leave a non-core ID as written (`normalize_command_ids` rewrites only core IDs and pack aliases); `execution/contract._admit` is handled in T021.

  Readers keep an unknown stored ID verbatim; writers refuse it. `CommandId.coerce` accepts a registered app ID verbatim. `commands.resolve` skips app IDs in `profile_overrides` with a warning.

  Tests: a `Ledger.save()` of a `dataset-onboard` run, followed by `index()` and `latest(command="dataset-onboard")`, stores the ID verbatim; a stored `cap.setup` row is found by `latest(command="cap.setup")` and by `latest(command="cap-setup")` and is never rewritten; a stored run of a deleted harness reads back verbatim without raising; `CommandId` round-trips an app ID; `profile_overrides` warns; routing, tag matching and `normalize_command_ids` (with `known_commands()` empty) all leave `dataset-onboard` as written; a tag scope `cap.setup` matches a `cap-setup` run through the registry alias (FR-009, FR-028, FR-034).

  — `src/dkify/store/runs.py`, `src/dkify/ledger/store.py`, `src/dkify/pipeline/auto.py`, `src/dkify/pipeline/clarification.py`, `src/dkify/config/types.py`, `src/dkify/commands.py`, `src/dkify/routing.py`, `src/dkify/tags/model.py`, `src/dkify/config/migrate.py`, `tests/test_app_harness_ledger.py`, `tests/test_config_types.py`, `tests/test_commands_catalog.py`, `tests/test_routing_policy.py`, `tests/test_tags.py`, `tests/test_config_migrate.py`
- [x] T030 [US7] [needs:T007,T008,T019] How an app run enters the ledger (FR-035, research R5): `runtime.invoke.build()` builds the registry, resolves the command with `command_id`, and for an `app:` owner reads the body through `command_bodies.app_body`, skips profile admission, and records `Run.command = <name>-<verb>`; an unknown ID raises `UnsupportedInvocation` before any agent starts. `dkify agents plan <agent> dataset-onboard` previews it. Tests: `run_headless` with a fake agent on `dataset-onboard` writes one ledger run and one `result.json` whose `command` is `dataset-onboard`; `normalize_command` is never called with it; an unregistered `nope-x` is refused with no run allocated. — `src/dkify/runtime/invoke.py`, `tests/test_app_harness_invoke.py`
- [x] T020 [P] [US7] [needs:T003] Withhold app runs from the wire:
  - Add the constant `APP_COMMAND_LOCAL_ONLY = "app-command-local-only"` and its message ("app commands run locally; the DK-OS handoff is deferred until after spec 016") in one place, `command_registry.py`.
  - `operational_sync.enqueue` returns before `project_sync_run` when the registry owns `run.command` as `app:<name>`, and records the run as withheld under the named refusal. This means no misleading "Operational export is pending".
  - `sync()` returns a `withheld` count computed from the ledger.
  - The telemetry exporter skips app runs under the same named refusal and counts them rather than reporting "rejected invalid contract".
  - Core runs sync unchanged.

  (FR-029) — `src/dkify/command_registry.py`, `src/dkify/operational_sync.py`, `src/dkify/telemetry/exporter.py`, `tests/test_command_registry.py`, `tests/test_operational_sync.py`, `tests/test_telemetry_exporter.py`
- [x] T021 [US7] [needs:T019,T020] Complete the hosted surface:
  - Add `dkify runs list [--command ID] [--json]` over `Ledger.index()`. It lists stored IDs verbatim, and `--command` matches the resolved ID and its registry aliases, never rewriting what is stored (SC-009, D029).
  - `runs submit` refuses an app ID before `normalize_command` and before any network call, exiting 2 with the named refusal `app-command-local-only`. The test asserts that no HTTP call is made.
  - `runs sync` prints `withheld: N (app-command-local-only)` when N > 0.
  - `execution/contract._admit` rejects an app ID with the same named refusal instead of a generic enum miss.

  — `src/dkify/runs_cli.py`, `src/dkify/execution/contract.py`, `tests/test_runs_cli.py`, `tests/test_execution_canonical.py`
- [x] T022 [US7] [needs:T021,T030] [kind:test] Test the contract invariant from `ledger-app-command-ids.md`. Patch `normalize_command` to raise on any input the registry does not own as core, then drive `dataset-onboard` through: `runtime.invoke` with a fake agent; ledger save, index and latest; `runs list --command`; the auto and conductor status reads; `operational_sync.enqueue` (withheld); telemetry export; `routing._canonical` (falls through to the default route); `tags/model._command_matches` (matched as written); `config/migrate.normalize_command_ids` (not rewritten); `runs submit`; `_admit`. Every surface must succeed or refuse as the contract specifies, with 0 raises from a ledger reader (FR-009, FR-028, SC-009). — `tests/test_app_harness_ledger.py`

## Phase 10 — US-8: Put harness rules and commands into agent context (P3)

- [x] T023 [US8] [needs:T008] Add `## App commands` to `render_generated_block`, between `## Domain packs` and `## This project and the tool`, and only when `project_root` has at least one valid harness. The section has one row per command, sorted by harness then verb: the ID, which is also the invocation (`/dataset-onboard` in claude and goose, `$dataset-onboard` in codex), and the description. It adds a `Rules: harness/<name>/RULES.md` line for each harness that declares `rules`, with the file's content never copied. An invalid harness is omitted rather than raised on. Tests: the block is byte-identical when there is no `harness/`, the sort order, the rules link, and no per-agent rules file (FR-022, R10). — `src/dkify/scaffold/context.py`, `tests/test_app_harness_context.py`

## Phase 11 — US-9: Signal the pack deprecation (P3)

*This phase has no dependencies and can run in the first wave.*

- [x] T024 [P] [US9] `add_pack` prints to stderr `packs are deprecated and will be removed in dkify 4.0; move app tooling to harness/<name>/harness.yaml`. The install and the exit code are unchanged. Test: CliRunner with a separate stderr, asserting that the exit code equals the pre-change value and that the pack files are installed (FR-030). — `src/dkify/packs/__init__.py`, `tests/test_pack_deprecation.py`

## Phase 12 — US-10: Migrate dotted pack command IDs to dashes (P2)

- [x] T031 [P] [US10] [kind:test] Capture the pre-rename pack fixture: from a scratch worktree at tag `v3.0.0rc2`, run `dkify pack add cap` on a copy of the extracted `scaffold-3.0.0rc1` fixture for claude, codex and goose, and archive only the files the pack wrote plus the resulting `.dk/manifest.json` as `tests/fixtures/pack-cap-3.0.0rc2.tar.gz`. Add a `rc1_project_with_cap` fixture that extracts rc1, overlays the archive and commits. Assert in the fixture that `.claude/skills/cap.setup/SKILL.md` exists and that `upgrade --check` on the untouched overlay under 3.0.0rc2 semantics would have been clean (the archive's manifest hashes match its files), following "Golden capture needs behavioral gates". — `tests/fixtures/pack-cap-3.0.0rc2.tar.gz`, `tests/conftest.py`
- [x] T032 [US10] [needs:T003] Rename every pack command in the wheel to `<slug>-<cmd>`: `templates/packs/*/pack.yaml` names and `requires.commands`, `templates/packs/*/commands/<slug>.<cmd>.md` file names, and every `/<slug>.<cmd>` cross-reference inside pack bodies, processes and bootstrap prose. `packs/validate.py` requires the `<slug>-` prefix and rejects a dotted name with the hint `rename to <slug>-<cmd>`. Regenerate `schemas/dk.pack.v1.json` (only the `name` description text changes). Update `tests/test_context.py` and the pack tests that assert dotted names. Tests: every shipped pack validates; `grep -rE '/[a-z]+\.[a-z]' templates/packs` finds no dotted command reference; a dotted name fails validation with the hint (FR-033). — `templates/packs/`, `src/dkify/packs/validate.py`, `schemas/dk.pack.v1.json`, `tests/test_pack_schema.py`, `tests/test_context.py`
- [x] T033 [US10] [needs:T009,T019,T032] Add the upgrade step `pack_command_ids`, after `app_harnesses` and before `core_plan` (research R12). For each manifest row owned by `pack:<slug>` whose path holds a dotted command directory or recipe name, compare disk with the recorded hash: schedule a pristine render for removal with its row, and report and keep an edited one with its row. The dashed renders come from the ordinary pack plan. The step runs whatever `--packs` says. Under `--check` it reports every pending rename, makes the exit non-zero, and writes nothing. Extend `config/migrate.normalize_command_ids` with the registry's pack aliases, so dotted pack IDs in typed `CommandId` fields (`auto.yaml` phases, `profile_overrides`) become dashed, written through `config/yaml_write.py` and reported. Tag `applies_to` is a free string and is not rewritten (its alias matching is tested in T019). `test_every_step_writes_nothing_when_dry` covers the step (FR-034). — `src/dkify/scaffold/upgrade_steps.py`, `src/dkify/config/migrate.py`, `tests/test_upgrade_steps.py`, `tests/test_config_migrate.py`
- [x] T034 [US10] [needs:T031,T033] [kind:test] Black-box US-10 and SC-010 on `rc1_project_with_cap`:
  - `upgrade --check` exits non-zero, names every dotted cap render, and the tree hash is unchanged;
  - hand-edit `.codex/skills/cap.run/SKILL.md`, then `upgrade`: every pristine dotted render and its row are gone, the dashed renders exist and are recorded, the edited `cap.run` render is kept, reported and keeps its row, and `cap-run` is still written;
  - a config reference to `cap.setup` is rewritten to `cap-setup` and reported;
  - a second `upgrade` changes 0 files and `upgrade --check` exits 0;
  - a bare `upgrade` and `upgrade --packs cap` behave the same;
  - a ledger row stored as `cap.setup` is untouched and found by `runs list --command cap.setup` and `--command cap-setup`;
  - apart from the kept edited render, no manifest key, render path, frontmatter `name` or context-block entry contains a dotted command ID.

  — `tests/test_pack_command_migration.py`

## Phase 13 — Polish & Cross-Cutting

- [x] T025 [needs:T011,T015,T016,T023] [NOHRN] FR-014 read-only gate. Take a tree hash of `harness/` before and after each of `init`, `upgrade`, `upgrade --check`, `upgrade --force` and `harness verify`, on valid, invalid, stale and deleted-render fixtures. It must be unchanged in every case. In the same task, activate `[NOHRN]` in `.dk/tags.yaml` with enforcement `python3 -m pytest -q -p no:cacheprovider tests/test_app_harness_readonly.py` (the active interpreter, as `[FROZN]` uses `python3`: CI runs from an activated `.venv`, not `.dk/.venv`), and regenerate the tag table and context copies with `.dk/.venv/bin/dkify tag activate NOHRN` or `.dk/.venv/bin/dkify context refresh`. — `tests/test_app_harness_readonly.py`, `.dk/tags.yaml`, `.dk/memory/tags.md`, `AGENTS.md`, `.goosehints`
- [x] T026 [needs:T015,T022,T023,T024,T034] [docs] Write the harness authoring guide. It covers:
  - the `harness.yaml` fields, including the reserved `lane` and `worktree_setup`;
  - command IDs: one dashed string, `dataset-onboard`, stored, shown and typed (`/dataset-onboard`, `$dataset-onboard`), and the names a harness may not use (`dk`, `dk-*`, core verbs, reserved plugin names);
  - the `--describe --json` contract and exit codes;
  - the CI snippet `dkify harness verify`;
  - the pre-release pin `>=3.1.0rc1,<4`;
  - removal semantics;
  - `dkify runs list`, and the fact that app runs stay local and are withheld from sync under `app-command-local-only` (the DK-OS handoff is deferred until after spec 016).

  Link the guide from the docs index. — `docs/user-guide/harnesses.md`, `docs/README.md`
- [x] T027 [needs:T026] [docs] Write the 3.1 release notes. The repo has no `CHANGELOG.md`, so this follows the `releases-3.0.md` convention. The notes cover app harnesses, `dkify harness verify`, `dkify runs list`, dashed command IDs everywhere and the one-time migration of dotted pack commands (`cap.setup` → `cap-setup`, historical runs keep their IDs), the pack deprecation (removal in 4.0), and the frozen contracts being unchanged. Link them from the docs index. — `docs/releases-3.1.md`, `docs/README.md`
- [x] T028 [needs:T002,T006,T012,T018,T022,T025,T027,T034] [intent:verify] Final gate, with evidence recorded in the run result:
  - `.dk/.venv/bin/pytest -q` is fully green;
  - `.dk/.venv/bin/dkify tag check` passes `[FROZN]`, `[NOHRN]` and `[NOLOG]`;
  - `python3 .dk/scripts/check-frozen-schemas.py` passes (sha256 pins; CI clones have no tags);
  - `.dk/.venv/bin/dkify upgrade --check` on this repo, which has no `harness/`, reads "Up to date";
  - `python -m dkify.schemas` produces no diff;
  - no dotted command ID remains in `templates/packs/`, in the app renders, or in the context block (FR-033, SC-010);
  - `.dk/.venv/bin/dkify graph declarations --feature 015-app-harness` is clean.

  — `tests/test_frozen_contracts.py`, `tests/test_app_harness_readonly.py`

---

## Dependencies & Execution Order

```
T001 ─┐
T003 ─┼─▶ T005 ─┬─▶ T006
      │         └─▶ T007 ─┐
T004 ─┤                   │
T029 ─┴───────────────────┼─▶ T008 ─┬─▶ T009 ─┬─▶ T011, T012
                          │         │         ├─▶ T013 ─▶ T016 ─▶ T017 ─┐
                          │         │         └─▶ T033 (+T032) ─▶ T034 ─┼─▶ T026
                          │         ├─▶ T010 ─┘                          │
                          │         ├─▶ T014 ─▶ T015 ────────────────────┼─▶ T018
                          │         ├─▶ T023                             │
                          │         └─▶ T030 (+T019)                     │
T003 ─▶ T019 ─┐                                                          │
T003 ─▶ T020 ─┴─▶ T021 ─▶ T022 (+T030) ─────────────────────────────────┘
T003 ─▶ T032;  T031 ─▶ T034
T002, T024: independent
T011+T015+T016+T023 ─▶ T025
T015+T022+T023+T024+T034 ─▶ T026 ─▶ T027 ─▶ T028 (also needs T002, T006, T012, T018, T025, T034)
```

The diagram shows the **declared** `needs:` edges only. `dkify graph` also makes every task wait for the whole preceding phase (`graph/build.py`: "phase order is executable structure"). With one phase per user story, the scheduler therefore runs the phases strictly in order, and parallelism exists only inside a phase.

**Waves** (verified with `dkify graph waves --feature 015-app-harness`: 34 tasks in 24 waves):

| Wave | Tasks | Wave | Tasks | Wave | Tasks |
|---|---|---|---|---|---|
| 1 | T001, T002 | 9 | T014 | 17 | T023 |
| 2 | T003, T004, T029 | 10 | T015 | 18 | T024 |
| 3 | T005 | 11 | T016 | 19 | T031, T032 |
| 4 | T006, T007 | 12 | T017 | 20 | T033 |
| 5 | T008 | 13 | T018 | 21 | T034 |
| 6 | T009, T010 | 14 | T019, T020 | 22 | T025, T026 |
| 7 | T011, T012 | 15 | T021, T030 | 23 | T027 |
| 8 | T013 | 16 | T022 | 24 | T028 |

**Parallel opportunities**: beyond the waves above, the declared edges leave four tracks independent that phase order serializes:
- the ledger track, T019 → T022, which needs only T003 (and T030 needs T008);
- the pack deprecation, T024, which needs nothing;
- the context section, T023, which needs only T008;
- the pack-ID migration, T031 → T034, which needs T003 and T009.

To use that slack, run a track as its own stage or worktree with `/dk-stage` or `/dk-swarm`. Do not merge the phases: one phase per story is what keeps each story independently testable.

**Critical path** (declared edges, 10 tasks; two chains tie):
- T001/T003 → T005 → T007 → T008 → T009 → T013 → T016 → T017 → T018 → T028;
- T001/T003 → T005 → T007 → T008 → T009 → T033 → T034 → T026 → T027 → T028.

Under phase order, the effective schedule is the 24 waves above.

**Shared files that force ordering** (declared on purpose so the graph orders them):
- `tests/test_app_harness_upgrade.py`: T009 → T013 → T016 → T017 → T018.
- `tests/test_upgrade_steps.py`: T009 → T012 → T033.
- `src/dkify/config/migrate.py` and `tests/test_config_migrate.py`: T019 → T033.
- `src/dkify/scaffold/upgrade_steps.py`: T009 → T033.
- `tests/test_app_harness_render.py`: T008 → T010 → T011.
- `tests/test_app_harness_validate.py`: T005 → T006.
- `tests/test_app_harness_verify.py`: T014 → T015 → T018.
- `tests/test_app_harness_ledger.py`: T019 → T022.
- `src/dkify/app_harness/__init__.py`: T005 → T008.
- `docs/README.md`: T026 → T027.

## Implementation Strategy

- **MVP** is Phases 1 to 3 (T001–T012 and T029): after them, a harness renders to three agents under dashed IDs, is recorded with provenance, and changes nothing for projects without `harness/`. US-2 (T013) comes almost free from the refresh table and should ship with it. US-3 (T014 and T015) completes the P1 set and unblocks the dk-data#371 pilot (SC-008).
- **The registry comes first** (T003). Every ID decision (collisions, body resolution, ledger, invocation, migration aliases) reads it, so a later task never has to guess ownership from a string.
- **Schema consolidation**: T006 and T032 are the only rows that write to `schemas/` (T032 only regenerates the `dk.pack.v1` description text). The frozen-contract pins (T002) are read-only on `schemas/`.
- **Riskiest rows**:
  - T009 (the upgrade step order and the `reconcile_owners` exception, which must not weaken the pack rule);
  - T019 and T030 (about a dozen call sites on the ledger hot path, and the invocation path every orchestrator uses);
  - T033 (deleting pristine pack renders by row: it must never delete an edited file or an omitted pack's rows).

  Give these the strongest reviewer, and run `test_upgrade_preserves_installed_pack_commands` and `test_every_step_writes_nothing_when_dry` in the gates of T009 and T033.
- **Complexity by phase**:

| Phase | Complexity |
|---|---|
| Setup | low |
| Foundational | medium (T003, T005 and T008 carry most of the logic) |
| US-1 | high (integration into two step pipelines) |
| US-2 | low |
| US-3 | medium-high (subprocess handling and the token matcher) |
| US-4, US-5, US-6 | low (tests over existing machinery) |
| US-7 | medium (breadth, plus the invocation path) |
| US-8 | low |
| US-9 | trivial |
| US-10 | medium (template rename breadth and per-row migration safety) |
| Polish | low |

- **Suggested staging** (for `/dk-stage`), one PR each:
  1. T001–T008 and T029 (foundation, with no user-visible change);
  2. T009–T013 (rendering live);
  3. T014–T018 (verify, removal, namespaces, requires);
  4. T019–T022 and T030 (ledger and invocation);
  5. T031–T034 (pack-ID migration; ship in the same release as stage 2, so no 3.1 build renders dotted pack commands);
  6. T023–T028 (context, deprecation, docs, gates).
