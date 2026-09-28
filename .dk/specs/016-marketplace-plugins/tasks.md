# Task Breakdown

**Branch**: `worktree-agent-ab15c4d8ea8c8cf40` (spec work; implementation branches are cut from `main` per stage)
**Spec**: [spec.md](spec.md)
**Plan**: [plan.md](plan.md) · [data-model.md](data-model.md) · [contracts/](contracts/) · [research.md](research.md)

## Task Format

```
- [ ] [ID] [P?] [Story?] [needs:IDs?] [kind:?] [intent:change|verify] Description — `file/path.ext`
```

See `.dk/templates/tasks-template.md` for the marker grammar. Each phase names the plan stage
(S0–S8) it delivers, so `/dk-stage` can cut the same PRs the plan describes. Rows that share a
file are ordered by `[needs:]`, and `dkify graph` keeps them out of the same wave.

**Hard gate:** nothing after T001 starts until spec 015 has merged DEP-1 to DEP-5 on `main`
(plan, "Dependency gate: spec 015"). Where a row says "via DEP-n", it calls 015's function
with the signature T001 records. It never builds a second mechanism.

## Phase 1 — Setup (S0: gate on spec 015)

*Run first. No code is written in this phase.*

- [x] T001 [docs] [intent:verify] Confirm DEP-1 to DEP-5 are merged on `main` (`reconcile_dropped(reconcile_owners=)`, `command_names.command_id`, `command_registry` with `Owner`/`Registry.build`/`register`/`resolve` and the `LOCAL_ONLY` table, `render_command` with goose `escape_body_braces`, and the `requires.dkify` check in `app_harness/validate.py`) and record each one's real module and signature in the plan's dependency table; renumber the DK056–DK063 block in `contracts/cli.md` if 015 claimed any of those codes (done 2026-09-28: DK056 is `doctor_checks/mesh.py`'s, #479, so the block is now DK057–DK064) — `.dk/specs/016-marketplace-plugins/plan.md`, `.dk/specs/016-marketplace-plugins/contracts/cli.md`

## Phase 2 — Foundational (S1 formats, S2 git and cache)

*Blocks every user story. S1 is pure formats; S2 is the only subprocess boundary plus the fixture marketplaces.*

### S1: formats

- [x] T002 [needs:T001] Create the `dkify.marketplace` package (a thin `__init__.py` holding only the package docstring; callers import submodules directly, as `dkify.scaffold` does, so no later row has to edit a shared barrel) and `hashing.content_hash(files)` with the exact byte layout of data-model §10 (POSIX relative path, NUL, 8-byte big-endian length, raw bytes, sorted), including the D034 two-trees-collide regression test (FR-021) — `src/dkify/marketplace/__init__.py`, `src/dkify/marketplace/hashing.py`, `tests/test_marketplace_formats.py`
- [x] T003 [needs:T002] Implement `index.py`: `dk.marketplace.v1` dataclasses, parse and validation (entry-level `visibility`/`scope` invalid, `scope` only on private, `kind: plugin|harness`, semver `version`, slug rule refusing `dk` and `dk-*`), and add two hand-written fixtures that mirror the live index shape (a leading comment block, then `schema`, `name`, `visibility` and `entries: []`, no `description`), each headed "hand-written to mirror the live index shape as of 2026-09-28; not a copy", which must validate unchanged; nothing is fetched or copied from `data-kinetic/dkify-marketplace-private` or the public source `data-kinetic/dkify-plugins` (FR-001, FR-002, FR-003, FR-006) — `src/dkify/marketplace/index.py`, `tests/fixtures/marketplaces/live-private.yaml`, `tests/fixtures/marketplaces/live-public.yaml`, `tests/test_marketplace_formats.py`
- [x] T004 [needs:T003] Implement `plugin.py`: `dk.plugin.v1` dataclasses and parse (`requires.dkify` replacing top-level `dkify:`, verbs, `requires.env` names, `requires.mcp_servers`, `*.example.yaml` config examples, optional runtime), and the secret-value scan built on the `ledger.store` redact patterns (FR-005, FR-006, FR-007) — `src/dkify/marketplace/plugin.py`, `tests/test_marketplace_formats.py`
- [x] T005 [needs:T004] Implement `lock.py`: `dk.lock.v1` read and write of `.dk/dkify.lock` (one row per entry: source, ref, sha, content_hash; rows sorted by name; no timestamp; byte-stable rewrite) (FR-021) — `src/dkify/marketplace/lock.py`, `tests/test_marketplace_formats.py`
- [x] T006 [P] [needs:T001] Add the per-owner `sources` record to `.dk/manifest.json` (rendered-from sha, content_hash, source, visibility, scope, and the `requires_env` and `requires_mcp_servers` name lists that offline check and doctor read, FR-025); write `SCHEMA_VERSION` 2 only when the record is non-empty, and keep refusing a newer schema as `state="future"` (FR-023, research R10, D037) — `src/dkify/scaffold/manifest.py`, `tests/test_manifest.py`
- [x] T007 [P] [needs:T001] Register `marketplace: {sources: [str]}` in `CONFIG_SCHEMA`, with the absent key meaning the private default (FR-008, D-016-02) — `src/dkify/config/registry.py`, `tests/test_config_registry.py`
- [x] T008 [needs:T003,T004,T005] Export `dk.marketplace.v1`, `dk.plugin.v1` and `dk.lock.v1` through the schema projection, regenerate the three JSON files, validate real `to_dict()` output against them, and add `test_frozen_contracts_unchanged`, which runs `.dk/scripts/check-frozen-schemas.py` by path (that script already pins the frozen contracts; no second pin) (SC-010) — `src/dkify/schemas/__init__.py`, `schemas/dk.marketplace.v1.json`, `schemas/dk.plugin.v1.json`, `schemas/dk.lock.v1.json`, `tests/test_schemas.py`

### S2: sources, git, cache, resolve

- [ ] T009 [needs:T007] Implement `sources.py`: the effective source list (FR-009 default when absent), `owner/repo` and any git location including a local path mapped to a fetch URL, and malformed/duplicate detection that DK064 reuses (FR-008, FR-009, FR-010, D-016-03) — `src/dkify/marketplace/sources.py`, `tests/test_marketplace_git.py`
- [ ] T010 [needs:T003,T004] Build the fixture marketplaces and the `marketplace_factory` fixture that replays `history.yaml` into a real git repo with `<name>--v<version>` tags: a public source with plugin `echo` (v1.0.0, and v1.1.0 that drops one verb for SC-008) and a private source with `hubspot-fixture` (FR-034, research R7) — `tests/marketplace_fixtures.py`, `tests/conftest.py`, `tests/fixtures/marketplaces/public/marketplace.yaml`, `tests/fixtures/marketplaces/public/history.yaml`, `tests/fixtures/marketplaces/public/plugins/echo/plugin.yaml`, `tests/fixtures/marketplaces/public/plugins/echo/commands/say.md`, `tests/fixtures/marketplaces/public/plugins/echo/commands/ping.md`, `tests/fixtures/marketplaces/private/marketplace.yaml`, `tests/fixtures/marketplaces/private/history.yaml`, `tests/fixtures/marketplaces/private/plugins/hubspot-fixture/plugin.yaml`, `tests/fixtures/marketplaces/private/plugins/hubspot-fixture/commands/setup.md`, `tests/fixtures/marketplaces/private/plugins/hubspot-fixture/hubspot.example.yaml`
- [ ] T011 [needs:T009,T010] Implement `git.py`, the only module that spawns git: `ls_remote_tags`, `fetch_commit` (shallow), `read_blob`, `list_tree`; environment from `os.environ` minus `GIT_ASKPASS`/`SSH_ASKPASS` plus `GIT_TERMINAL_PROMPT=0`; stderr classified, never echoed; `SourceAccessError` (repo + `gh auth login` remedy) and `IntegrityError` raised `from None`; test that a sentinel token never appears in any recorded `argv` (FR-011, FR-012, `[NOLOG]`) — `src/dkify/marketplace/git.py`, `tests/test_marketplace_git.py`
- [ ] T012 [needs:T002,T011] Implement `cache.py` source materialisation: the per-user cache root (research R3), atomic materialise of `(name, sha)`, re-hash on every use against the lock, a half-written directory ignored; cold and warm cache tests (FR-022, FR-026) — `src/dkify/marketplace/cache.py`, `tests/test_marketplace_git.py`
- [ ] T013 [needs:T011] Implement `resolve.py`: `name[@version]` plus `--source` to `Resolved(entry, source, ref, sha)`; not-found lists the sources searched; a name in two sources is refused until `--source` (D-016-04); a `harness` entry is refused with the 3.4 message; a missing tag is `no tag <ref> in <source>`; an unreadable source is never skipped (FR-012, FR-013, FR-014, FR-015, US9) — `src/dkify/marketplace/resolve.py`, `tests/test_marketplace_git.py`

## Phase 3 — US1 + US4: install a plugin; missing access is a hard error (P1) (S3)

*The MVP. Ends with `dkify plugin add` working against both fixture sources, and every failure leaving the tree unchanged.*

- [ ] T014 [US1] [needs:T005,T006,T012,T013] Implement the install `Changeset` (`writes`, `deletes`, `manifest`, `lock`) and `apply()`: snapshot every touched path, write files, then `manifest.json`, then `dkify.lock` last; on any exception restore the snapshot, remove created files and re-raise (FR-013, SC-004) — `src/dkify/marketplace/install.py`, `tests/test_plugin_lifecycle.py`
- [ ] T015 [US1] [needs:T014] Implement install `add`: `requires.dkify` via DEP-5, `Registry.build` then `Registry.register(Owner("plugin", <name>), ids)` via DEP-3 before any write (reserved names, core verbs and collisions refused there), and `Registry.build` extended to register every installed plugin from `manifest.sources` with no aliases, render every verb as `<plugin>-<verb>` for claude, codex and goose via DEP-4 (`render_command`; goose with `escape_body_braces=True`) with bodies that call `dkify plugin exec` (D038), rows under owner `plugin:<name>` (version-free), seed config examples into `.dk/plugins/<name>/` only when absent (D-016-17), merge `requires.env` names into `.env.example` through the existing env artifact, and write the `sources` record with the index's visibility and scope and the plugin's `requires.env` and `requires.mcp_servers` names (FR-013, FR-014, FR-020, FR-030, FR-035) — `src/dkify/marketplace/install.py`, `src/dkify/scaffold/owned.py`, `src/dkify/command_registry.py`, `tests/test_plugin_lifecycle.py`, `tests/test_command_registry.py`
- [ ] T016 [US1] [needs:T015] Add `dkify plugin add` and `dkify plugin list` (offline; state `ok`, `re-render required` or `drift`) with human output and `--json` (`dk.plugin.result.v1`, `dk.plugin.list.v1`) through `emit_json`, and register the `plugin` sub-app; tests for install at the index version, `@1.0.0` pinned while the fixture index lists `1.1.0`, already-installed no-op, `requires.dkify` refusal and namespace collision (FR-013, FR-014, FR-019, US1) — `src/dkify/plugin_cli.py`, `src/dkify/cli.py`, `tests/test_plugin_lifecycle.py`
- [ ] T017 [US4] [needs:T016] Prove missing access changes nothing: `test_access_failure_changes_nothing[add]` compares a tree hash before and after, asserts the stem `needs read access to <repo>; run \`gh auth login\``, and asserts no token in output (FR-012, SC-004) — `tests/test_plugin_lifecycle.py`
- [ ] T018 [P] [US1] [needs:T007] Make `dkify init` write `marketplace: {sources: [data-kinetic/dkify-marketplace-private]}` explicitly, and leave `upgrade` adding nothing to existing configs (FR-009, D-016-02) — `src/dkify/scaffold/init_steps.py`, `tests/test_init.py`

## Phase 4 — US2: CI verifies installed plugins offline (P1) (S4)

- [ ] T019 [US2] [needs:T016] Put `plugin:<name>` owners into the upgrade plan: when the lock row equals `manifest.sources[owner]`, classify rows from disk against `Entry.sha256` only (no git, no cache read); when they differ, `--check` reports `re-render required: <name>` and exits 1; a real `upgrade` fetches the pin (FR-012 error if unreadable) and runs `classify/apply`; with lock = sources it re-renders only from a warm cache and otherwise prints the `--rerender` hint; owners are reconciled only when their plan is present (FR-023, FR-024) — `src/dkify/scaffold/upgrade_steps.py`, `tests/test_upgrade_steps.py`, `tests/test_plugin_offline_check.py`
- [ ] T020 [US2] [needs:T019] Write `test_check_makes_no_network_or_git_call` (socket connect and `marketplace.git` subprocess patched to fail, cache emptied), the hand-edited-render LOCAL case, the lock-moved "re-render required" case, and `test_add_then_check_is_up_to_date` (SC-001, SC-002, US2) — `tests/test_plugin_offline_check.py`, `tests/test_plugin_lifecycle.py`
- [ ] T021 [US2] [needs:T019] Add the upgrade regression with a plugin installed: bare, `--check` and `--packs` upgrades on claude, codex and goose surfaces leave plugin rows intact (lessons 2026-09-12) — `tests/test_upgrade.py`
- [ ] T022 [US2] [needs:T019] Add doctor checks DK057–DK064 (lock parse, lock/rows mismatch, re-render required, missing `requires.env`, missing `requires.mcp_servers`, `requires.dkify` excluded, `connectors` retired, malformed or duplicate source) and register them, all offline (FR-025, D-016-10) — `src/dkify/doctor_checks/plugins.py`, `src/dkify/doctor_checks/__init__.py`, `tests/test_doctor.py`
- [ ] T023 [P] [US2] [needs:T016] Extend `dkify check`: the lock parses, every lock row has manifest rows, each plugin's `requires.env` names are set via `scaffold/env.py`, and each `requires.mcp_servers` name is configured for an agent; both lists are read from `manifest.sources[owner]`, with a cold-cache test (FR-025) — `src/dkify/check.py`, `tests/test_check.py`

## Phase 5 — US3: private content never leaves (P1) (S6)

*The sender rows are independent of each other once T024 lands; each proves both directions in its own test file, and T032 adds the parametrised SC-003 suite over the whole inventory.*

- [ ] T024 [US3] [needs:T005,T006] Implement `leak.py`: `RecordView`, `Refusal`, `Provenance.load` (manifest + lock, offline) and `classify` with rules 1–3 of the leak-rule contract, fail-closed `source unknown` for a non-core command ID the owner registry does not resolve to an installed owner, `PLUGIN_COMMAND_LOCAL_ONLY = "plugin-command-local-only"` and `LOCAL_ONLY["plugin"] = LocalOnly(PLUGIN_COMMAND_LOCAL_ONLY, …)` added to `command_registry.py`, mirroring `APP_COMMAND_LOCAL_ONLY` / `LOCAL_ONLY["app"]`, for public plugin command records (no call-site change: `wire_refusal`/`local_only` read the table; T024 owns the comment at `command_registry.py:52`) (D035, D-016-20), checked after the leak rules, and `INVENTORY_IN` / `INVENTORY_NA` (FR-027) — `src/dkify/marketplace/leak.py`, `src/dkify/command_registry.py`, `tests/test_leak_rule.py`
- [ ] T025 [P] [US3] [needs:T024] Apply the leak check to operational run sync: in `enqueue()` for non-`dk-*` commands insert the row as `withheld` with the refusal as receipt, and in `sync()` classify each pending row before `_request`, mark it `withheld` and report it once (inventory `run_sync`, `run_sync.enqueue`) — `src/dkify/operational_sync.py`, `tests/test_operational_sync.py`
- [ ] T026 [US3] [needs:T025] Feed the v2 `feature` section's task-node files into the `RecordView` and withhold the whole envelope when the section carries private content (inventory `feature_sync`) — `src/dkify/feature_sync.py`, `src/dkify/operational_sync.py`, `tests/test_feature_sync.py`
- [ ] T027 [P] [US3] [needs:T024] Apply the leak check to feature publication before the `features/sync` POST (task-row files plus artifact paths), add the `withheld` publication state, and report refusals in `dkify feature publish/sync` human and `--json` output (inventory `task_sync`) — `src/dkify/task_sync.py`, `src/dkify/feature_cli.py`, `tests/test_task_sync.py`
- [ ] T028 [P] [US3] [needs:T024] Apply the leak check per outbox item before `post_to_sink`: move a refused item to `outbox/withheld/`, append one `withheld` line to `sent.jsonl`, and report it in `telemetry flush` and `telemetry status` (inventory `telemetry`) — `src/dkify/telemetry/flush.py`, `tests/test_telemetry_cli.py`
- [ ] T029 [P] [US3] [needs:T024] Apply the leak check in the local worker before `…/events` and `…/result`, abandoning the lease with reason `leak-rule refusal` (inventory `worker`) — `src/dkify/local_worker.py`, `tests/test_local_worker.py`
- [ ] T030 [P] [US3] [needs:T024] Apply the leak check before the DK-OS result `_post`, exiting with the refusal on stderr instead of posting (inventory `execution_ingest`) — `src/dkify/execution/poster.py`, `tests/test_execution_poster.py`
- [ ] T031 [US3] [needs:T025] Apply the leak check in `dkify runs submit` before the `runs/dispatch` POST (exit 1 with the refusal line), refuse a plugin command ID there and in `execution/contract._admit` with `plugin-command-local-only` at the same points 015 refuses app IDs, and print or JSON-report withheld rows in `dkify runs sync` (inventory `runs_dispatch`; reporting for `run_sync`) — `src/dkify/runs_cli.py`, `src/dkify/execution/contract.py`, `tests/test_runs_cli.py`
- [ ] T032 [US3] [needs:T026,T027,T028,T029,T030,T031] Write the SC-003 suite parametrised over `INVENTORY_IN`: `test_private_record_is_withheld`, `test_public_record_is_sent` (a core record touching a public plugin file), `test_rest_of_batch_is_sent`, `test_orphan_plugin_command_fails_closed`, `test_withheld_is_reported_once`, `test_refusal_holds_no_content` `[NOLOG]`, and `test_every_network_module_is_inventoried`, including the pinned N/A control-plane request bodies (FR-029, SC-003) — `tests/test_leak_rule.py`
- [ ] T033 [US3] [needs:T032] Flip `[NOLEAK]` to `active: true`, run `dkify tag check` until it passes, and refresh the generated context files that list active tags (plan S6 exit gate) — `.dk/tags.yaml`, `AGENTS.md`, `CLAUDE.md`, `.goosehints`

## Phase 6 — US5: update and remove a plugin (P2) (S4)

- [ ] T034 [US5] [needs:T016,T019] Implement `dkify plugin update <name>[@version] [--force] [--rerender]`: not-installed and already-at-version messages; a same-ref SHA or hash mismatch is `tag moved: …` with nothing written; otherwise build the `plugin:<name>` plan through `refresh.classify/apply` (UPDATE, LOCAL kept, `--force` backs up to `.dk/.upgrade-backup/NNN/`), drop rows the new version no longer renders via DEP-1's `reconcile_dropped`, never touch seeded config; `--rerender` refetches the current pin and cannot combine with `@version` (FR-016, FR-022, FR-024, SC-008) — `src/dkify/marketplace/install.py`, `src/dkify/plugin_cli.py`, `tests/test_plugin_lifecycle.py`
- [ ] T035 [US5] [needs:T034] Implement `dkify plugin remove <name> [--force]`: whole-owner removal via DEP-1 (`reconcile_owners={"plugin:<name>"}`; extend `reconcile_dropped`'s owner guard, which today raises `ValueError` for anything but `app:`, to admit `plugin:` owners by the same mechanism), the `sources` record and the lock row (the plugin then drops out of the next `Registry.build`, with no unregister call); refuse a LOCAL row unless `--force` (backup first); refuse when an installed `app:` harness names the plugin in `requires.plugins` unless `--force`; list kept config and `.env.example` names (FR-017, D-016-14) — `src/dkify/marketplace/install.py`, `src/dkify/plugin_cli.py`, `src/dkify/scaffold/refresh.py`, `tests/test_plugin_lifecycle.py`
- [ ] T036 [US5] [needs:T035] Cover the update/remove edges: `test_update_drops_rows_the_new_version_no_longer_renders` (SC-008), `test_moved_tag_is_refused` (FR-022), `test_access_failure_changes_nothing[update,rerender]` (SC-004), already-latest no-op, and remove's kept-files listing — `tests/test_plugin_lifecycle.py`
- [ ] T037 [P] [US5] [needs:T035] Prove dkify never writes Claude marketplace keys: pre-seeded `extraKnownMarketplaces` and `enabledPlugins` in `.claude/settings.json` are byte-identical after add, update, remove and upgrade (FR-031) — `tests/test_claude_settings_untouched.py`

## Phase 7 — US7: the public path works (P2)

- [ ] T038 [US7] [needs:T036] Write `test_public_lifecycle_without_credentials` (`HOME`, `GH_TOKEN` and `gh` removed; add, `upgrade --check`, update, remove against the public fixture) and `test_adding_public_source_is_one_line` (config diff is one added line) (SC-005, SC-006, FR-011) — `tests/test_plugin_lifecycle.py`

## Phase 8 — US1 runtime: plugin code in its own environment (P1) (S5)

*Scheduled after US5 because it extends `install.py` and `plugin_cli.py`, which US5 also edits.*

- [ ] T039 [US1] [needs:T012,T035] Build a plugin's runtime venv in the cache with `uv` (research R4), pinned to the lock SHA and rebuilt when the pin changes; `add` and `update` prepare it before the transaction; never touch `.dk/.venv`; add a runtime to the `echo` fixture (FR-026) — `src/dkify/marketplace/cache.py`, `src/dkify/marketplace/install.py`, `tests/fixtures/marketplaces/public/plugins/echo/runtime/pyproject.toml`, `tests/fixtures/marketplaces/public/plugins/echo/runtime/echo_runtime/__init__.py`, `tests/fixtures/marketplaces/public/history.yaml`, `tests/test_plugin_exec.py`
- [ ] T040 [US1] [needs:T039] Add `dkify plugin exec <name> [-- args…]`: build the environment on a cold cache (FR-012 error without access), pass `DK_PROJECT_ROOT` and `DK_PLUGIN_CONFIG`, `os.execv` on POSIX and `subprocess.run` plus exit on Windows, exit code passed through; tests on a cold and a warm cache and that `.dk/.venv` is unchanged (FR-026) — `src/dkify/plugin_cli.py`, `tests/test_plugin_exec.py`

## Phase 9 — US6 + US9: marketplace authors validate a source (P2, P3) (S7)

- [ ] T041 [US6] [needs:T008,T010] Implement `validate.py` structural checks, reporting all findings: MK001 index schema, MK002 entry visibility/scope, MK003 public scope, MK004 path and manifest (plugin via `dk.plugin.v1`; harness via 015's harness manifest schema, US9), MK005 `requires.dkify` specifier, MK006 reserved or non-slug name, MK010 secret value, MK015 symlink or submodule (FR-001–FR-007, FR-018) — `src/dkify/marketplace/validate.py`, `tests/test_marketplace_validate.py`
- [ ] T042 [US6] [needs:T041] Add the tag checks: MK007 current version has no tag, MK008 local tag differs from `origin` (skipped with a named notice when there is no `origin`), MK009 content changed since the current tag without a version bump, compared by `content_hash` (FR-004, D-016-05) — `src/dkify/marketplace/validate.py`, `tests/test_marketplace_validate.py`
- [ ] T043 [US6] [needs:T042] Add the public-source checks: MK011 customer name (case-insensitive whole word, from `--customer-names <file>`; the refusal names entry and file, never the name), MK012 dependency outside this source, MK013 reference to a private source, MK014 public source without `--customer-names` (FR-028, D-016-08) — `src/dkify/marketplace/validate.py`, `tests/test_marketplace_validate.py`
- [ ] T044 [US6] [needs:T043] Add `dkify marketplace validate [<path>] [--customer-names <file>] [--json]` (`dk.marketplace.validate.v1`), register the sub-app, and add the defect fixture history so `test_refuses[<defect>]` covers all six SC-007 classes plus a harness entry validated like any other (FR-018, FR-019, SC-007, US9) — `src/dkify/marketplace_cli.py`, `src/dkify/cli.py`, `tests/fixtures/marketplaces/defects/marketplace.yaml`, `tests/fixtures/marketplaces/defects/history.yaml`, `tests/test_marketplace_validate.py`

## Phase 10 — US8: hubspot and google replace connectors (P2) (S8)

*Last on purpose: deleting `connectors` before its replacements can be installed would leave a gap.*

- [ ] T045 [US8] [needs:T044] Add `RETIRED_PACKS` so `dkify pack add connectors` fails with the stem naming `dkify plugin add hubspot` and `dkify plugin add google`, and make `upgrade` keep an existing `pack:connectors` owner and report the retirement, never delete it (FR-033, D-016-13) — `src/dkify/packs/__init__.py`, `src/dkify/scaffold/upgrade_steps.py`, `tests/test_connectors_retired.py`
- [ ] T046 [US8] [needs:T045] **Entry condition: X1 is done** (hubspot and google are tagged in `data-kinetic/dkify-marketplace-private` and its validate CI is green); X1 is cross-repo, so it is checked by hand and recorded in `stage-status.md`, not a `[needs:]` edge. Delete `templates/packs/connectors/`, move the mapping-form `runtime.tests` case from the connectors pack to a synthetic pack in the schema tests and the projection comment, and add `test_wheel_has_no_connectors_pack` (built-wheel listing) and `test_existing_install_is_kept_and_reported` (3.0.0rc1 scaffold, DK063) (FR-033, SC-009, D-016-11) — `templates/packs/connectors/pack.yaml`, `templates/packs/connectors/bootstrap.md`, `templates/packs/connectors/config.example.yaml`, `templates/packs/connectors/commands/connectors.setup.md`, `templates/packs/connectors/runtime/pyproject.toml`, `templates/packs/connectors/runtime/connectors/__init__.py`, `templates/packs/connectors/runtime/connectors/__main__.py`, `templates/packs/connectors/runtime/connectors/gog.py`, `templates/packs/connectors/runtime/connectors/hubspot.py`, `templates/packs/connectors/runtime/tests/test_connectors.py`, `src/dkify/schemas/__init__.py`, `tests/test_schemas.py`, `tests/test_connectors_retired.py`

## Phase 11 — Polish & Cross-Cutting (S8)

- [ ] T047 [needs:T040,T046] Write the SC-011 sweep `[NOLOG]`: a sentinel `GH_TOKEN` set for a full private-fixture lifecycle (add, check, update, exec, remove, upgrade); grep captured output, logs, the project tree and the cache for it and find zero (FR-035, SC-011) — `tests/test_no_token_anywhere.py`
- [ ] T048 [P] [docs] [needs:T046] Write the plugins user guide (sources, add/update/remove/list/exec, the lock, offline check, leak-rule refusals, validate for marketplace authors) and add entries to the commands reference and the migration guide (connectors to hubspot/google, rollback to 3.1 needs `plugin remove` first) — `docs/user-guide/plugins.md`, `docs/user-guide/commands.md`, `docs/user-guide/migrating.md`
- [ ] T049 [P] [docs] [needs:T046] Write the 3.2 release notes: plugins and marketplaces, manifest schema 2 (older dkify refuses rather than corrupts), connectors retired, public plugin command records withheld until a wire version admits them (D035) — `docs/releases-3.2.md`
- [ ] T050 [intent:verify] [needs:T033,T037,T038,T047,T048,T049] Run the full suite (`.dk/.venv/bin/pytest -q`), `python -m dkify.schemas --check`, `dkify tag check`, and `dkify upgrade --check` on this repo, which must read "Up to date"; record the evidence in the feature changelog — `.dk/specs/016-marketplace-plugins/memory/changelog.md`

## Cross-repo (X1, not a row here)

FR-032 lands in `data-kinetic/dkify-marketplace-private`, not in this repo, so it is not a
task row (`dkify graph` would read its paths as this repo's). After T044 merges and before
the 3.2 tag: author `plugins/hubspot/` and `plugins/google/` from the connectors pack's two
halves (setup body, runtime, tests), add their `marketplace.yaml` entries, tag
`hubspot--v1.0.0` and `google--v1.0.0`, and run `dkify marketplace validate` in that repo's
CI. Exit: its CI is green and SC-001 passes by hand on a machine with access. T046 deletes
the pack only after the source for X1 has been copied out of it.

---

## Dependencies & Execution Order

```
T001 (S0 gate)
 ├─ T002 → T003 → T004 → T005 ──────────────┐
 │           └────┴─ T010 (fixtures)         │
 ├─ T006 [P] (manifest sources) ─────────────┤
 ├─ T007 [P] (config key) → T009, T018       │
 │  T003,T004,T005 → T008 (schemas)          │
 │  T009 + T010 → T011 (git) → T012, T013    │
 └───────────────────────────────────────────┴→ T014 → T015 → T016 (plugin add/list)
T016 → T017 (US4)          T016 → T019 (upgrade) → T020, T021, T022      T016 → T023 [P]
T005,T006 → T024 (leak) → T025, T027–T030 [P]; T025 → T026, T031 → T032 → T033
T016,T019 → T034 (update) → T035 (remove) → T036, T037 [P] → T038 (public path)
T035 → T039 (runtime) → T040 (exec)
T008,T010 → T041 → T042 → T043 → T044 (validate CLI)
T044 → T045 → T046 (connectors retired)
T040,T046 → T047;  T046 → T048 [P], T049 [P];  all → T050
```

**Critical path:** T001 → T002 → T003 → T004 → T005 → T008 … → T014 → T015 → T016 → T019 →
T034 → T035 → T039 → T040 → T047 → T050. The index/plugin/lock chain and `install.py` are the
spine: `install.py` is edited by T014, T015, T034, T035 and T039 in that order.

**Parallel opportunities (12 rows marked `[P]`, plus independent lanes):**

- After T001: T002, T006 and T007 start together.
- After T016: T017, T019, T023 and the leak lane (T024) are independent of each other.
- After T024: T025, T027, T028, T029 and T030 touch disjoint sender modules and tests.
- The validate lane (T041–T044) needs only T008 and T010, so it can run beside Phases 3–8.
- T037 runs beside T036; T048 and T049 run beside T047.

**Shared files `dkify graph` will serialise:** `tests/test_marketplace_formats.py`
(T002–T005), `tests/test_marketplace_git.py` (T009, T011–T013), `install.py` and
`tests/test_plugin_lifecycle.py` (T014–T017, T020, T034–T036, T038), `plugin_cli.py` (T016,
T034, T035, T040), `cli.py` (T016, T044), `validate.py` (T041–T044), `operational_sync.py`
(T025, T026), `upgrade_steps.py` (T019, T045), `schemas/__init__.py` and `tests/test_schemas.py`
(T008, T046), `tests/fixtures/marketplaces/public/history.yaml` (T010, T039).

## Implementation Strategy

- **MVP:** Phases 1–3 (S0–S3). `plugin add` against both fixtures with the transaction and
  the FR-012 error is the first testable increment.
- **Stages map to PRs.** Each stage is branched from `main` and merged before the next opens
  (lessons 2026-09-20). S0 = T001; S1 = T002–T008; S2 = T009–T013; S3 = T014–T018;
  S4 = T019–T023, T034–T038; S5 = T039–T040; S6 = T024–T033; S7 = T041–T044;
  S8 = T045–T050. Remove (T035) and T037 sit in S4 because T035 needs update (T034) and both
  edit `install.py`.
- **Stage order:** S5 depends on S4 (T039 needs T035). Only S6 and S7 depend on nothing later
  than S1–S2, so they can run in separate worktrees with `/dk-swarm` beside S3–S5. S8 is
  last, and its entry gate also requires X1 (see T046).
- **Schema work** (T006, T008) is consolidated in S1 so `/dk-swarm` never has two lanes
  regenerating `schemas/`.

| Phase | Stage | Complexity | Why |
|---|---|---|---|
| 1 Setup | S0 | Low | read and record; blocks everything |
| 2 Foundational | S1, S2 | Medium | pure formats are easy; `git.py` auth and error hygiene is the careful part |
| 3 US1 + US4 | S3 | High | the transaction and the 015 integration points |
| 4 US2 | S4 | High | upgrade ownership rules; offline proof |
| 5 US3 | S6 | Medium–High | seven senders, each with its own handled marker |
| 6 US5 | S4 | Medium | reuses `refresh.classify/apply` and DEP-1 |
| 7 US7 | S4 | Low | tests over existing code |
| 8 Runtime | S5 | Medium | uv venv in the cache; `execv` |
| 9 US6 + US9 | S7 | Medium | 15 checks, tag comparison against `origin` |
| 10 US8 | S8 | Low | deletion plus a named refusal |
| 11 Polish | S8 | Low | sweep, docs, final verification |
