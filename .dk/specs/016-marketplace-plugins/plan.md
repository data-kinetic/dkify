# Implementation Plan — 016-marketplace-plugins (dkify 3.2)

**Branch**: `worktree-agent-ab15c4d8ea8c8cf40` (spec work). Implementation branches are cut from `main` per stage.
**Date**: 2026-09-27
**Spec**: [spec.md](spec.md) · **Research**: [research.md](research.md) · **Data model**: [data-model.md](data-model.md) · **Contracts**: [contracts/](contracts/) · **Quickstart**: [quickstart.md](quickstart.md)

## Summary

**Primary requirement**: A project installs a versioned integration plugin from a git
marketplace it can read. dkify pins it by commit in a committed lock, renders its commands for
every agent, verifies it offline in CI, and never lets private-source content leave through
an outbound path.

**Technical approach**: A new `dkify.marketplace` package holds four pure formats: the index,
the plugin manifest, the lock and the content hash. It holds one module that spawns git, and
the install, leak and validate logic. Rendering, manifest ownership, the owner registry and
`requires.dkify` come from spec 015 (DEP-1 to DEP-5) and are called, not rebuilt. `upgrade`
treats each `plugin:<name>` owner as one more plan owner. When the lock matches what was
rendered, that owner is classified from disk hashes alone, so CI needs no network. Every
outbound sender calls one provenance predicate at send time. The `connectors` pack leaves the
wheel, and `hubspot` and `google` are authored in the private marketplace repo.

## Technical Context

| Dimension | Value |
|-----------|-------|
| Language/Version | Python ≥ 3.11 (CI 3.11/3.13/3.14; dogfood 3.12) |
| Primary Dependencies | Typer, Rich, PyYAML (+ ruamel for config writes), `packaging` (specifiers, already a dependency). **No new runtime dependency.** External tools: `git` (required for marketplace ops), `gh` (optional credential helper), `uv` (plugin runtimes) |
| Storage | Committed files `.dk/dkify.lock` (new) and `.dk/manifest.json` (`sources` record, schema 2); per-user cache `<cache>/dkify/plugins/<name>/<sha>/`; existing SQLite queues gain a `withheld` state |
| Testing Framework | pytest ≥ 8 + `typer.testing.CliRunner`, with real git fixture repos replayed from `tests/fixtures/marketplaces/` (research R7). `jsonschema` (dev) for dual validation |
| Target Platform | macOS and Linux developer machines and GitHub Actions. Windows: `plugin exec` falls back to `subprocess.run` |
| Project Type | CLI |
| Performance Goals | `upgrade --check` adds no network and O(rows) hashing per plugin. `plugin add` is dominated by one shallow fetch |
| Constraints | Offline `--check`; frozen `dk.execution.v2`, `dk.run.sync.v2` and `dk.routing.v1` byte-identical; no token held, logged or in `argv`; never write `.claude/settings.json` marketplace keys; 015 lands first |
| Scale/Scope | Two pilot plugins. Sources: a handful per project. Entries per index: tens |

No `[NEEDS RESEARCH]` remains. Each unknown is settled in [research.md](research.md), R1 to R11.

## Constitution Check

There is no `.dk/memory/constitution.md`. The gates are `.dk/memory/principles.md` and the
active tags.

| Gate | Status | Notes |
|------|--------|-------|
| Simple: no speculative code | PASS | No `plugin verify` verb (D-016-06), no MCP config writes (D-016-10), no registration sender (D-016-12), no Claude marketplace JSON (3.3). One git module, one leak predicate, one hash function |
| Complete: the job fully done | PASS | Every FR is mapped to a component and a test below. The outbound inventory is total and pinned by a test |
| Senior | PASS | Reuses `refresh.classify/apply`, `reconcile_dropped`, the backup dir, `emit_json`, the doctor `Check` registry, the config registry and the schema projection. No second mechanism |
| Plan before code | PASS | This plan; stages below |
| Verify before done | PASS | Each stage has an exit gate with named tests |
| No unnecessary dependencies | PASS | `platformdirs` rejected (R3); `packaging` already present |
| `[NOLOG]` | PASS (designed) | Token never in dkify's memory (R2). Git stderr classified, never echoed. Errors raised `from None` (lessons 2026-09-27). Refusals carry no content. SC-011 sweep test |
| Frozen contracts | PASS (designed) | No wire field added. `<name>-<verb>` records are refused rather than forced onto `^dk-` patterns (D035). SC-010 byte check |

## Dependency gate: spec 015

016 **cannot start implementation** until spec 015 has landed DEP-1 to DEP-5. `.dk/specs/015-*`
has since merged (#486, #488, #493). Stage S0 is the gate. It checks each dependency
against 015's merged code and records the shapes it finds, and this plan adapts to them rather
than forking (spec, "Dependencies").

| Dep | What 016 calls | Confirmed on `main` at 5937dd3 (T001, 2026-09-28) |
|---|---|---|
| DEP-1 | open owners and whole-owner removal | `dkify.scaffold.refresh.reconcile_dropped(plan, m, project_root, *, prefixes, retired=(), mode=Mode.UPGRADE, reconcile_owners=frozenset()) -> list[Orphan]`. `Entry.owner` accepts any `<kind>:<name>`. **Today it raises `ValueError` for any `reconcile_owners` entry that is not `app:<name>`.** T035 extends that guard to admit `plugin:<name>` owners by the same mechanism (no second path), and `plugin remove` passes `reconcile_owners={"plugin:<name>"}`, so pristine rows are pruned and edited ones kept unless `--force`. T034 is unaffected: update drops rows through the owner's plan, not `reconcile_owners` |
| DEP-2 | non-`dk-` command IDs | `dkify.command_names.command_id(value, registry, *, strict=True) -> str` raises `ValueError("Unknown command: …")` for an ID no owner resolves (writers); `recorded_command_id(value, registry) -> str` is the reader form and never raises |
| DEP-3 | the command registry | `dkify.command_registry`: `Owner(kind, name)`; `Registry.register(owner, ids, aliases=())` raises `RegistryConflict(problems)`; `Registry.resolve(value) -> Resolution(id, owner, via)`; `Registry.copy()`; `Registry.build(project_root, templates_dir=None)`, which never raises and keeps its refusals on `.refusals`; `Registry.core_and_packs(project_root, templates_dir=None)`. The named local-only refusals are a table, `LOCAL_ONLY: dict[kind, LocalOnly]` (`LOCAL_ONLY["app"]` = `app-command-local-only`), plus the separate fail-closed `UNOWNED` (`unowned-command-local-only`), read through `wire_refusal(command, registry, owner=None) -> LocalOnly \| None` and `local_only(command, registry)`. 016's plugin refusal is **`PLUGIN_COMMAND_LOCAL_ONLY` plus `LOCAL_ONLY["plugin"]`** (`plugin-command-local-only`, D-016-20), mirroring the app pair (`APP_COMMAND_LOCAL_ONLY` and `LOCAL_ONLY["app"]`): no call-site change. 016 adds one source to `Registry.build`: each installed plugin from `manifest.sources`, as `Owner("plugin", <name>)` with dashed IDs and no aliases. `plugin add` builds the registry and calls `register` for the new owner before any write, so a collision refuses with nothing changed. Reserved names: there is no single `RESERVED` constant. They come from `dkify.app_harness.validate.reserved_reason(name, verbs) -> str \| None` (`dk`, `dk-*`, core verbs) and `RESERVED_PLUGIN_NAMES` (`plane`, `hubspot`, `google`, `slack`, `plaid`, reserved as *harness* names) |
| DEP-4 | the render path | `INTEGRATIONS[agent]().render_command(command_id, description, body)`; goose's adds keyword-only `literal_body=False, escape_body_braces=False`. Precedent: `dkify/app_harness/plan.py:44` passes `escape_body_braces=True` for goose only (D032), which keeps `$ARGUMENTS` |
| DEP-5 | `requires.dkify` enforcement | `dkify.app_harness.validate.requires_error(name, dkify_range, version=None) -> HarnessError \| None`. It uses packaging's **default** pre-release handling, so `3.1.0rc1` fails `>=3.1` and passes `>=3.1.0rc1` (research R6, corrected). 016 imports it and never writes a second specifier check |

When the DK-OS handoff (deferred until after 016) adds a wire version that admits
`<name>-<verb>`, the `plugin-command-local-only` refusal for public-source plugin command
records turns into "sent", with no change to the leak predicate.

## Project Structure

```
src/dkify/
├── marketplace/                  # NEW package — everything plugin/marketplace-specific
│   ├── __init__.py               # package docstring only; callers import submodules
│   ├── hashing.py                # content_hash(files) — data-model §10; the ONE definition
│   ├── index.py                  # dk.marketplace.v1 dataclasses, parse, schema validation
│   ├── plugin.py                 # dk.plugin.v1 dataclasses, parse, FR-006/FR-007 checks
│   ├── lock.py                   # dk.lock.v1 read/write (sorted, no timestamp)
│   ├── sources.py                # config → Source list; default (FR-009); location → URL
│   ├── git.py                    # THE ONLY module that spawns git: ls-remote, shallow fetch,
│   │                             #   show/cat-file, credential helper, stderr classification
│   ├── cache.py                  # cache root (R3), atomic materialise, re-hash, runtime venv (R4)
│   ├── resolve.py                # name[@ver] + --source → Resolved(entry, source, ref, sha)
│   ├── install.py                # add / update / remove: plan for owner plugin:<n>, transaction
│   ├── leak.py                   # Provenance, RecordView, Refusal, INVENTORY_IN / INVENTORY_NA
│   └── validate.py               # `marketplace validate` checks MK001–MK015
├── plugin_cli.py                 # NEW: `dkify plugin add|update|remove|list|exec`
├── marketplace_cli.py            # NEW: `dkify marketplace validate`
├── cli.py                        # register the two sub-apps
├── config/registry.py            # `marketplace: {sources: [str]}` in CONFIG_SCHEMA
├── scaffold/init_steps.py        # init writes the default sources
├── scaffold/manifest.py          # `sources` record; SCHEMA_VERSION 2, written only when non-empty
├── scaffold/upgrade_steps.py     # plugin owners in the plan; offline classification; re-render rules
├── packs/__init__.py             # RETIRED_PACKS: connectors → named error; report on upgrade
├── doctor_checks/plugins.py      # NEW: DK057–DK064
├── doctor_checks/__init__.py     # register the checks
├── check.py                      # lock + env checks
├── schemas/__init__.py           # EXPORTS += dk.marketplace.v1, dk.plugin.v1, dk.lock.v1
├── operational_sync.py           # leak check in enqueue (non-dk) and sync(); `withheld` state
├── feature_sync.py               # graph task files feed RecordView.files
├── task_sync.py                  # leak check before features/sync; `withheld` publication state
├── telemetry/flush.py            # leak check per outbox item; outbox/withheld/; journal line
├── local_worker.py               # leak check before events/result; abandon on refusal
├── execution/poster.py           # leak check before result post
└── runs_cli.py                   # leak check before runs/dispatch; refusal output in `runs sync`
schemas/
├── dk.marketplace.v1.json        # generated
├── dk.plugin.v1.json             # generated
└── dk.lock.v1.json               # generated
templates/packs/connectors/       # DELETED (FR-033)
tests/
├── fixtures/marketplaces/
│   ├── public/                   # marketplace.yaml, plugins/echo/…, history.yaml
│   ├── private/                  # marketplace.yaml, plugins/hubspot-fixture/…, history.yaml
│   ├── defects/                  # one history step per SC-007 defect class
│   └── live-private.yaml, live-public.yaml   # hand-written to mirror the live index shape (FR-001)
├── marketplace_fixtures.py       # marketplace_factory: replay history → real git repo + tags
├── test_marketplace_formats.py   # index / plugin / lock / hash (pure)
├── test_marketplace_git.py       # ls-remote/fetch against fixtures; auth error mapping; no token in argv
├── test_plugin_lifecycle.py      # US1, US4, US5, US7, SC-001/004/005/008
├── test_plugin_offline_check.py  # US2, SC-002 (network disabled)
├── test_leak_rule.py             # US3, FR-029, SC-003 (parametrised over the inventory)
├── test_marketplace_validate.py  # US6, US9, SC-007
├── test_connectors_retired.py    # US8, SC-009
├── test_claude_settings_untouched.py  # FR-031
└── test_no_token_anywhere.py     # SC-011 sweep
docs/user-guide/plugins.md        # NEW user guide; commands.md and migrating.md gain entries
```

## Components

Dependencies point downward. Nothing in `marketplace/` imports a CLI module.

```
plugin_cli / marketplace_cli / upgrade_steps / doctor / senders
        │                │               │              │
     install ─────── validate           │            leak
   ┌───┴───┬────────┐    │               │              │
resolve  cache   (015 render,          lock ◄──────────┘ (reads manifest.sources + lock)
   │       │      namespace, owner,
 sources  git      requires)
   │       │
 index  plugin  hashing
```

| Component | Responsibility | Depends on | FRs |
|---|---|---|---|
| `hashing` | the content hash, one definition | — | FR-021 |
| `index` | parse and validate `marketplace.yaml` | `packaging` | FR-001–003, FR-006 |
| `plugin` | parse and validate `plugin.yaml`; secret-value scan | `index` (slug rule), `ledger.store` redact patterns | FR-005–007 |
| `lock` | read and write `.dk/dkify.lock` | — | FR-021 |
| `sources` | the effective source list; location → URL | config | FR-008–010 |
| `git` | the only subprocess boundary: `ls_remote_tags`, `fetch_commit`, `read_blob`, `list_tree`; `SourceAccessError`, `IntegrityError` | `sources` | FR-011, FR-012 |
| `cache` | materialise `(name, sha)`, re-hash on use, build the runtime venv | `git`, `hashing` | FR-026 |
| `resolve` | find the entry across sources; D-016-04 ambiguity; harness refusal | `sources`, `git`, `index` | FR-013–015, US9 |
| `install` | add/update/remove as one transaction: build a plan for `plugin:<n>`, run 015's namespace and requires checks, render via DEP-4, seed config, merge env names, write manifest then lock | all of the above, `scaffold.refresh`, `scaffold.manifest`, `scaffold.owned` | FR-013, 016, 017, 020, 022, 024, 030 |
| `leak` | provenance at send time; inventory | `lock`, `scaffold.manifest` | FR-027, 029 |
| `validate` | the MK checks, tag immutability, public-source rules | `index`, `plugin`, `git`, `hashing` | FR-004, 018, 028 |
| `upgrade_steps` (changed) | include plugin owners; offline rule; re-render rules | `lock`, `install` (plan builder), `cache` | FR-023, 024 |
| `doctor_checks.plugins`, `check` | offline health | `lock`, `plugin` (cached manifest if present), `scaffold.env` | FR-025 |
| senders (changed) | call `leak.classify`, record the refusal, advance the marker | `leak` | FR-027 |
| `packs` (changed) | connectors retirement | — | FR-033 |

### Transactional install (FR-013 "any failure leaves the project unchanged", SC-004)

All network, validation and render work (steps 1 to 7 in [contracts/cli.md](contracts/cli.md))
runs before any write and produces a `Changeset`: `writes: dict[Path, bytes]`,
`deletes: list[Path]`, `manifest: Manifest` and `lock: Lock`. `Changeset.apply()` snapshots
the current bytes of every path it will touch into a temporary directory, then writes files,
then `manifest.json`, then `dkify.lock` last. On any exception it restores the snapshot,
removes files it created, and re-raises. The lock is last so that an interrupted apply leaves
lock ≠ `sources`, which the next `upgrade --check` reports instead of calling it up to date.
The runtime venv is built in the cache during step 7, outside the project, so it is not part
of the transaction.

### Offline `upgrade --check` (FR-023, SC-002)

For each `plugin:<n>` owner, `upgrade_steps` compares `lock.entries[n]` with
`manifest.sources["plugin:<n>"]`:

- **Equal.** No plan is built from the source. Each row is classified from disk bytes against
  `Entry.sha256` only: UPTODATE, or LOCAL if edited, or a missing file (reported as drift). No
  git call is made, and the cache is not read.
- **Different or missing.** `--check` reports `re-render required: <n>` as drift (exit 1) and
  never "Up to date". A real `upgrade` fetches the pinned SHA (FR-022/FR-024), builds the
  owner's plan and runs `classify/apply`. If the source can't be read it fails with FR-012's
  message.

A real `upgrade` with lock = `sources` **re-renders** a plugin owner only when its SHA is
already in the local cache, which lets a renderer change in a new dkify reach plugin files
without network. On a cold cache it leaves the owner untouched and prints one line
(`hubspot: renders not refreshed (source not cached; run \`dkify plugin update hubspot --rerender\`)`).
`--rerender` fetches the current pin and re-renders without moving it. This is the
one place 016 accepts staleness, and it is reported.

Plugin owners are only ever reconciled when their plan is present (lessons, 2026-09-12: "an
omitted pack plan is not a removal plan").

### Auth and error hygiene (FR-011, FR-012, `[NOLOG]`)

See research R2. In addition, `SourceAccessError` and `IntegrityError` are raised `from None`,
so git's stderr never sits in `__cause__`/`__context__` (lessons, 2026-09-27, "Sanitize
diagnostics before building an exception chain"). `git.py` builds its environment from
`os.environ` minus `GIT_ASKPASS`/`SSH_ASKPASS`, the repository-local variables
`git rev-parse --local-env-vars` lists (hard-coded) and the `GIT_CONFIG_PARAMETERS` /
`GIT_CONFIG_COUNT`/`KEY_*`/`VALUE_*` set, plus `GIT_TERMINAL_PROMPT=0`, following the
`mesh/backends/git.py:37` `_ENV` precedent (Stage 2 review). git ≥ 2.24 is required
(`--end-of-options`); each call has a 300 s wall clock (process group killed) behind
`http.lowSpeedLimit=1000`/`http.lowSpeedTime=30`, and fetches run with
`fetch.fsckObjects=true`, hooks off, `protocol.ext.allow=never` and
`--no-recurse-submodules`.

## Testing Strategy

The whole suite runs offline against replayed fixture repos (FR-034). There is no live
marketplace test. Test names carry the tags they prove (`[NOLOG]`, `[IDMPT]`).

| Criterion | Test (file::name) | Proof |
|---|---|---|
| SC-001 | `test_plugin_lifecycle::test_add_then_check_is_up_to_date` | two CLI calls; the second prints "Up to date." |
| SC-002 | `test_plugin_offline_check::test_check_makes_no_network_or_git_call` | `socket.connect` and `marketplace.git` subprocess patched to fail; the cache emptied first |
| SC-003 | `test_leak_rule::*` parametrised over `INVENTORY_IN` + `test_every_network_module_is_inventoried` | 100% of IN rows, both directions; N/A rows pinned |
| SC-004 | `test_plugin_lifecycle::test_access_failure_changes_nothing[add,update,rerender]` | tree hash before = after; the message names the repo and the remedy |
| SC-005 | `test_plugin_lifecycle::test_public_lifecycle_without_credentials` | `HOME`, `GH_TOKEN` and `gh` removed from the env; add → check → update → remove |
| SC-006 | `test_plugin_lifecycle::test_adding_public_source_is_one_line` | config diff is exactly one added line |
| SC-007 | `test_marketplace_validate::test_refuses[<defect>]` ×6 | each defect fixture gives its MK code |
| SC-008 | `test_plugin_lifecycle::test_update_drops_rows_the_new_version_no_longer_renders` | the v1.1 fixture drops one verb; no row and no file left |
| SC-009 | `test_connectors_retired::test_wheel_has_no_connectors_pack` (built wheel listing) + `test_pack_add_connectors_names_both_replacements` | |
| SC-010 | `tests/test_schemas.py` drift gate + `test_frozen_contracts_unchanged` | sha256 of the three frozen files equals the 3.0.0rc2 values |
| SC-011 | `test_no_token_anywhere::test_sweep` `[NOLOG]` | a sentinel `GH_TOKEN` value set for the whole lifecycle; grep of captured output, logs, the project tree and the cache finds zero |
| FR-031 | `test_claude_settings_untouched` | pre-seeded `extraKnownMarketplaces`/`enabledPlugins` are byte-identical after add, update, remove and upgrade |
| FR-022 | `test_plugin_lifecycle::test_moved_tag_is_refused` | retag the fixture; update refuses; the tree is unchanged |
| US8 upgrade | `test_connectors_retired::test_existing_install_is_kept_and_reported` | the 3.0.0rc1 scaffold with connectors; upgrade keeps the files; doctor DK063 |

Also:

- The pure-format tests validate real `to_dict()` output against the projected JSON schemas,
  never hand-written examples (stack.md, "Schemas").
- The upgrade regression covers bare, `--check` and `--packs` upgrades on claude, codex and
  goose surfaces with a plugin installed (the lesson from 2026-09-12).
- `test_marketplace_git::test_token_never_in_argv`: records every `argv` passed to subprocess
  during an authenticated fixture fetch and asserts the sentinel is absent.

The suite runs with `.dk/.venv/bin/pytest -q`. The full suite stays green on each stage.

## Stages (PR-sized; each is branched from `main` and merged before the next opens)

Each stage merges before the next is cut (lessons, 2026-09-20, "Stacked PRs lose work silently").

| Stage | Delivers | Exit gate |
|---|---|---|
| **S0** Gate on 015 | Confirm DEP-1 to DEP-5 on `main`; record their actual signatures in this plan's dependency table | every DEP row names a merged function; no code written |
| **S1** Formats | `hashing`, `index`, `plugin`, `lock`; manifest `sources` + conditional schema 2; three schema exports; `marketplace` config key | `test_marketplace_formats`, `test_schemas` drift, the live-index fixtures validate, frozen-contract check |
| **S2** Git and cache | `sources`, `git`, `cache`, `resolve`; fixture marketplaces + `marketplace_factory` | `test_marketplace_git` (tags, fetch, auth error mapping, no token in `argv`, cold/warm cache, half-written cache ignored) |
| **S3** Add and list | `install` add with the transaction; config seed; env names; render via DEP-4; registration via DEP-3; `plugin_cli` add/list; `init` default sources | US1, US4, US7 (add), SC-004, SC-006 |
| **S4** Update, remove and upgrade | `plugin update` (+`--rerender`), `plugin remove` (after update, because both edit `install.py`), upgrade integration, offline `--check`, doctor DK057–DK064, `check` | US2, US5, US7 (remove), SC-001, SC-002, SC-005, SC-008, FR-022, FR-031 |
| **S5** Runtime | runtime venv in the cache, `plugin exec` | a fixture plugin with a runtime runs through `plugin exec` on a cold and a warm cache; never in `.dk/.venv` (a test asserts `.dk/.venv` is unchanged) |
| **S6** Leak rule | `leak` + every IN sender + the `withheld` states + refusal output | `test_leak_rule` (SC-003), `test_no_token_anywhere` (SC-011); flip `[NOLEAK]` to `active: true` in `.dk/tags.yaml`, and `dkify tag check` passes |
| **S7** Validate | `marketplace validate` MK001–MK015 | `test_marketplace_validate` (SC-007, US6, US9) |
| **S8** Retire connectors and pilots | delete `templates/packs/connectors/`; `RETIRED_PACKS`; DK063; move the `test_schemas.py:229` mapping-form case to a synthetic pack; docs (`plugins.md`, `commands.md`, `migrating.md`); release notes | `test_connectors_retired` (SC-009, US8); full suite; `dkify upgrade --check` on this repo reads "Up to date" |
| **X1** (cross-repo, `data-kinetic/dkify-marketplace-private`) | `plugins/hubspot/` and `plugins/google/` from the connectors pack's two halves (setup body, runtime, tests), `marketplace.yaml` entries, tags `hubspot--v1.0.0` and `google--v1.0.0`, CI running `dkify marketplace validate` | the repo's CI is green on validate; manual SC-001 on a machine with access. It lands after S7 (needs validate) and before the 3.2 tag |

S5 depends on S4, because the runtime (T039) extends `install.py` after remove (T035). Only
S6 and S7 depend on nothing later than S1–S2, so they can run in parallel worktrees
(`/dk-swarm`) beside S3–S5. S8 is last: it waits for S7 and for X1, because deleting
`connectors` before its replacements exist in the private source would leave a gap.

## Deployment

- **Release**: dkify 3.2.0 (wheel via hatchling; `templates/` and `schemas/` force-included).
  Pre-release `3.2.0rc1` first, dogfooded on this repo and one scaffolded project with both
  pilots installed.
- **Order**: 015 (3.1) ships → S0–S8 merge → X1 publishes the tags → `3.2.0rc1` → an early
  adopter runs `plugin add hubspot`/`google` and `pack remove connectors` → `3.2.0`.
- **Existing projects**: `upgrade` adds nothing to config (D-016-02). The absent key means
  the private default. A `pack:connectors` owner is reported by upgrade and DK063 and is never
  deleted (D-016-13).
- **Rollback**: a project can go back to 3.1 only after `dkify plugin remove` for every
  plugin, and only to **3.1.0 or later**. From 3.1.0 every manifest writer refuses a
  schema-2 manifest (`manifest.save` raises `ManifestRefused` for `state="future"` or a
  newer schema on disk, and the command exits 1), so nothing corrupts it (research R10).
  **3.0.0rc4 and older are not safe**: their `load` also returns `future`, but several
  load-then-save paths never check it (`pack add` through `_aggregate_env` and the MCP
  merge, `pack refresh`, the configure CI seed, `makefiles.install_pack`), so they rewrite a
  schema-2 manifest as schema 1 and drop every entry and the `sources` record. The release
  notes say so.
- **DK-OS**: nothing to deploy. DK-OS v3 supersedes Carbon, and the registration handoff in
  spec.md is deferred until after 016.

## Complexity Tracking

| Area | Violation | Justification | Approved By |
|------|-----------|---------------|-------------|
| Second Python environment per plugin | 013 NFR-002 / "one interpreter" rule | Amended by A003 (accepted 2026-09-25/27); the environment lives in the user cache, not the project | owner (A003) |
| Manifest schema 2 | a committed-file format bump | only written when a plugin is installed; older dkify refuses rather than corrupts (R10, D037) | autonomous, open for owner review |
| Content hash length field | deviates from the clarified Q1 layout | without it two different trees can collide (R5, D034) | autonomous, open for owner review |
| Public plugin command records withheld | US7 "records flow" only for core-command records in 3.2 | frozen `^dk-` wire patterns (SC-010); lifted by DEP-2 or a later wire version (D035) | autonomous, open for owner review |
| LLM providers and `store serve` outside the leak rule | FR-027 says "every outbound path" | processors and a user-owned network, not publication destinations; named in the inventory so the exclusion is visible (D036) | autonomous, open for owner review |
| `plugin exec` indirection in rendered bodies | one more verb | keeps renders machine-independent and `--check` offline (R4, D038) | autonomous |
