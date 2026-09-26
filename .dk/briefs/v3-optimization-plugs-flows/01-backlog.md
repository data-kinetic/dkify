# dkify open backlog: themes, clean-up and v3 dependencies

Snapshot: 71 open issues (`gh issue list -R data-kinetic/dkify --state open`, 2026-09-26). The code was checked against a read-only clone of `main` at `4ed5db2` (#451), version `3.0.0rc1`. The clone is in `plugin-research/tmp/repo`, and a scratch `dkify init` project is in `plugin-research/tmp/proj`.

Themes: **A** = plugin/harness/marketplace split · **B** = code clean-up or efficiency · **C** = scaffold or installed-artifact footprint · **D** = correctness bug · **E** = DK-OS integration · **F** = other or stale.

## Counts

| Theme | Count | Issues |
|---|---|---|
| A: plugin/harness split | 7 | 439, 440, 441, 442, 443, 444, 446 |
| B: clean-up/efficiency | 6 | 225, 263, 296, 333, 368, 406 |
| C: scaffold footprint | 4 | 326, 387, 430, 445 |
| D: correctness | 36 | 224, 231, 235, 254, 262, 272, 274, 275, 279, 280, 281, 282, 283, 288, 291, 292, 295, 301, 307, 311, 323, 329, 346, 352, 359, 360, 361, 374, 380, 386, 390, 416, 424, 437, 438, 448 |
| E: DK-OS integration | 9 | 67, 183, 369, 370, 371, 372, 419, 420, 421 |
| F: other/stale | 9 | 233, 245, 246, 271, 309, 319, 320, 348, 432 |

About 20 of the 36 D issues are dkd (distributor) follow-ups filed by DK-OS-v3. Several of them cluster and should merge (see below).

## Issues by theme

### A: plugin / harness / marketplace split

| # | Title (short) | Assessment | Rec. |
|---|---|---|---|
| 446 | EPIC: packs → plugins, harnesses, marketplaces | The umbrella for v3. Approved. | keep (parent) |
| 444 | spec 013 amendment A003 | Must land before any 3.1 code. It is docs/spec only. | keep; do first |
| 439 | 3.1 repo-local app harness | Verified: `normalize_command` (`command_names.py:7-15`) forces a `dk-` prefix, so `dataset.onboard` is rejected today. `source_sha256` is defined (`scaffold/manifest.py:73`) but only ever read, never written. | keep |
| 440 | 3.2 plugin mechanics + marketplaces + lock | Large. The connectors pilot is `templates/packs/connectors` (10 files). | keep |
| 441 | 3.3 Plane → plugin | Verified: 5,880 vendored lines in `templates/scaffold-orchestrate`, 21 test files mention plane, and init with Plane off still seeds `plane:` (`config.yaml:28-32`), `plane-bindings.yaml`, `memory/plane.md` and `scripts/bash/plane-bootstrap.sh`. | keep |
| 442 | 3.4 marketplace harnesses, Stryker pilot | Depends on 440. | keep |
| 443 | 3.5+ pack eject, retire vocabulary | Should also take legacy `.dk-<slug>/` layout removal (clean-up #8). | keep; widen scope |

### B: clean-up / efficiency

| # | Assessment | Rec. |
|---|---|---|
| 368 | W1 dkify-core/CLI split. It overlaps v3 (plugin runtimes, the packaging shape) and the ARC retirement (`execution/server.py`, 460 lines, still present). It needs dedup clean-up #2 first. It conflicts with v3 sequencing unless ordered explicitly. | keep; sequence vs 3.2 (owner decision) |
| 406 | Have dkd adopt the shared `classify_environment_failure`. This is dedup. | keep as parent of the dkd retry cluster (merge in 272, 281, 283) |
| 225 | The tagcheck whole-tree walk has a fixed `_NEVER_WALK` (`tags/check.py:23-26`) and no gitignore awareness. Still real. | merge with 224 into one "tagcheck in CI" issue |
| 263 | Graph/implement friction from the #244 pilot: 11.8k-line whole-file `graph.json` rewrites and other items. It is a grab-bag. | re-scope: split out the graph.json per-feature write; close the rest or fold them in |
| 296 | Preserved rejected worktrees accumulate. | merge with 333 into "run-state retention: prune refs + worktrees, doctor reports" |
| 333 | `refs/dkify/attempts/*` are never pruned. | merge into 296 (or vice versa) |

### C: scaffold / installed-artifact footprint

| # | Assessment | Rec. |
|---|---|---|
| 445 | Retire the legacy `dk.*` render dirs. The mechanism already exists: `KNOWN_PRISTINE_UNTRACKED` (`scaffold/artifacts.py:201`), consumed at `scaffold/refresh.py:231`. S. | keep; do with 3.1 |
| 430 | Follow-ups to the CLAUDE.md pointer conversion (`upgrade.py:~819` hashes the whole file). | keep (S) |
| 326 | Upgrade's "kept your X" message should show a diff summary. | keep (S) |
| 387 | Pin Dockerfile base images by digest (runtime-base, runner, pack templates). | keep |

### D: correctness

| # | Assessment | Rec. |
|---|---|---|
| 448 | declared-outputs follow-ups | keep |
| 438 | attribution false positives | keep (low) |
| 437 | The vendored dkd tree is overwritten without a backup. Data loss. | keep, P2. Shrinking the vendored tree (clean-up #4) narrows the surface |
| 424 | Worktree setup hook. It is a field reserved in `harness.yaml` (`worktree_setup`). | keep; lands with or before 3.1 |
| 416 | Flaky timing test | keep |
| 390 | Swarm drops non-tick tasks.md edits (the `gitops.merge keep_ours` path) | merge into 311 (same landing path) |
| 311 | Engine landing makes a merge commit; dkd is linear | keep (parent of 390) |
| 386 | `pnpm -s <bin>` guidance. No bad form found in `templates/commands` or `src` by grep; `tag check` detection may still be missing. | verify; likely close after a check |
| 380, 374, 235, 254, 307, 301, 352, 346 | implement/auto UX and correctness | keep |
| 231 | A spec edit during implement stales the certificate | keep as parent; merge in 361 |
| 361 | The certificate-voiding task is not the one refused | merge into 231 |
| 360 | Rich eats `[model:]`. Still real: `implement_cli.py:983,989`, `feature_cli.py:41` and `graph_cli.py:376` print `f"[red]{exc}[/red]"` unescaped. 54 such sites. | keep; fix at the root (clean-up #7) |
| 359 | Allocate docs still promise `[model:]` markers | keep (docs, S) |
| 329 | Ledger sorts timestamps as text. Verified at `store/runs.py:183`. | keep |
| 323 | jev consistency gaps | keep |
| 272, 281, 283 | dkd retry/escalation gaps (`empty_response` listed at `dkd/config.py:51` but never produced; retry deadline; context overflow) | merge into 406 as one "dkd retry policy" issue |
| 280, 282 | The provider is sent a parameter the model rejects (temperature; max_tokens vs max_completion_tokens) | merge: one "per-model supported-parameters" fix |
| 274, 279 | doctor/check ignore dkd `load_warnings`; DK031 advice is destructive | merge (both are `doctor.py` ~1296-1310) |
| 275 | Allocator rule routes a kind off its chain | keep; could join 274 |
| 288, 291, 292, 295 | dkd CLI/agent/sandbox hardening | keep (low) |
| 262 | cost_usd is never recorded; cache tokens are dropped | keep, P2 |
| 224 | tagcheck `command` kind fails in the stack-neutral CI job | merge with 225 |

### E: DK-OS integration

| # | Assessment | Rec. |
|---|---|---|
| 370 | W3 Clerk PKCE + DK-OS org keys, P1 | keep |
| 369, 371, 372 | W2/W4/W5 gateway egress, routing policy, enrolment on /v1 | keep (372 is blocked) |
| 419, 420 | Org config fetch; agent inbox | keep (after 3.0) |
| 421 | mesh respond Idempotency-Key | keep; really a D bug in `mesh/backends/http.py:376-390` |
| 183 | `DK_API_TOKEN` accepts any token type. Written against Carbon's guard, which W3 replaces with DK-OS org keys. | merge into 370 |
| 67 | Multi-org auth, Carbon-era. DK-OS puts the org in the `X-DKOS-Org` header by slug (#372). | merge into 370/372, or re-scope |

### F: other / stale

| # | Assessment | Rec. |
|---|---|---|
| 245 | **Fixed** by PR #339 (`create-new-feature.sh:77-90`, `--no-branch`) but still open. | **close** |
| 246 | `/dk-start` (blocked). It overlaps `/dk-auto`, which already runs specify→analyze, and it adds a command, against the footprint goal. | re-scope as `dk-auto --interactive`, or close |
| 233 | Agent parity. v3 renders harness/plugin skills to all 7 agents, so the per-agent frontmatter work in 3.1 touches the same adapters. | keep; coordinate with 3.1 |
| 271 | Stale codex/gemini CLI model ids | keep (chore, S) |
| 319 | flash-lite over-explores | close, or fold into routing tuning |
| 309, 320 | Jev scope-creep signal; Jev findings | keep (design) |
| 348 | Offer namespace registration in init/doctor | keep (S) |
| 432 | dk-nudge durable tick | keep (feature) |

**Nothing in the backlog is subsumed outright by v3 beyond the A issues themselves.** Partial overlaps:
- #441 subsumes the Plane-seed footprint.
- #443 should absorb legacy pack-layout removal.
- #368 overlaps 3.2 packaging.
- #424 and #233 are 3.1 inputs.

## Code-health scan: clean-up opportunities (prioritised)

Largest modules (`src/dkify`, 61k lines total): `pipeline/implement.py` 2038, `doctor.py` 1883, `distributor.py` 1652, `scaffold/upgrade.py` 1576, `scaffold/init.py` 1521, `pipeline/auto.py` 1233, `packs/__init__.py` 1208, `implement_cli.py` 1137, `scaffold/context.py` 1097. The vendored dkd is 11k lines, and `dkd/cli.py` alone is 1640.

| P | Item | Evidence | Size | New issue? |
|---|---|---|---|---|
| 1 | **Split the god functions into step/check tables.** Every v3 phase edits init, upgrade and `--check`, and each of those is one monolith today. | `doctor.collect` is 1355 lines (`doctor.py:337`, 44 DK codes). `run_upgrade` is 950 lines (`scaffold/upgrade.py:567`). `init_command` is 824 lines (`scaffold/init.py:697`). `implement_task` is 625 lines (`pipeline/implement.py:1055`). | L (do upgrade/init first: M each) | yes |
| 2 | **One tasks.md parser.** dkify parses tasks.md twice in its own process: its own `graph/fingerprint.py` plus the packaged `dkd.tasks`, which it already loads (`pipeline/model_choice.py`, `config/qualified.py`; `_STDLIB_ONLY` at `pipeline/retry_policy.py:30` already admits `tasks`). | `continues_row` `graph/fingerprint.py:126` ↔ `dkd/tasks.py:213`; `held_back` `:282` ↔ `:516`; `unmet_dependencies` `pipeline/implement.py:823` ↔ `dkd/tasks.py:588`. dkd carries 7 "duplicated because dkd runs without dkify" comments (`tasks.py`, `lanes.py`, `agent/prompts.py`). | M | yes |
| 3 | **Other dkify↔dkd duplicates.** Extend the `packaged_dkd_module` pattern: dkd stays standalone and dkify imports from it. | Redaction: `ledger/store.py:67-98` ↔ `dkd/telemetry/recorder.py:56-88` (near-identical). `make_run_id`: `ledger/schema.py:168` ↔ `dkd/telemetry/schema.py:141`. `validate_verdict`: `pipeline/reviewer.py:143` ↔ `dkd/verify/reviewer.py:127`. `head_sha`/`rollback_to`: `pipeline/gitops.py:58,448` ↔ `dkd/git/rollback.py:22,50`. `plan_waves`: `pipeline/swarm.py:69` ↔ `dkd/agent/scheduler.py:45`. `_print_untouched_declared`: `implement_cli.py:260` ↔ `dkd/cli.py:57`. `_atomic_write` ×4 (`mesh/backends/local.py:69`, `ledger/store.py:133`, `telemetry/outbox.py:140`, dkd recorder). | M | yes (#406 is one instance) |
| 4 | **Shrink the default scaffold.** A default `dkify init . --ai claude` (dev profile) writes 271 files / 2.7 MB. | `.dk/distributor` is 125 files / 1.5 MB, including **vendored dkd `tests/` (71 files, 580K)** shipped into every project. `.dk/scripts/typesafe/test_*.py` ×4. With Plane off it still writes the Plane seeds (see #441). With mesh off it still writes `memory/mesh.md`, `mesh-git-sync.sh` and `mesh-status-brief.sh`. `dk-blk.png` is written twice (`.dk/`, `.claude/`). `debug-*.template.json` ×2 are seeded. Use `RETIRED_VENDORED_FILES` (`packs/__init__.py:334`) to retire the vendored tests safely. | M (tests-out S; mesh gating S; Plane = #441) | yes |
| 5 | **Two MCP-config renderers; free the word "harness".** | `harnesses.py` (256 lines, `class Harness` :37, used by `auth_cli.py:391`) duplicates the per-agent `scaffold_mcp` (`agents/claude.py:618`, `agents/codex.py:121-163` mcp-remote, `agents/goose.py:548`). v3 renames this module to `agent_clis.py` in 3.5, but 3.1 introduces `dkify harness verify`, so rename and fold it before 3.1. | S–M | yes (pull forward from #443) |
| 6 | **Retire the ARC execution server.** #368 says ARC is retired. | `execution/server.py` (460 lines, "Authenticated ARC worker"), wired from `execution/cli.py:64`, with tests `test_arc_limits.py`, `test_execution_worker.py`, `test_execution_canonical.py`. | S–M | part of #368; can go alone |
| 7 | **Escape Rich markup at the root.** | 54 `console.print(f"[red]{exc}[/red]")` sites in `src/dkify` (e.g. `implement_cli.py:983,989`, `feature_cli.py:41`, `graph_cli.py:376`), and 35 separate module-level `Console()` objects. Add one `output.error()` helper. This fixes #360 and its whole class. | S | fold into #360 |
| 8 | **Split `packs/__init__.py` (1208 lines: CLI + installer + validation + legacy layout)** into manifest, installer and CLI, so `plugin.yaml` (3.2) reuses the installer. | Dual layout `.dk-<slug>/` vs `.dk/packs/<slug>/` handled at `packs/__init__.py:572-586`, `doctor.py:670,759`, `check.py:525`, `scaffold/context.py:592`. | M | yes (3.2 prep) |
| 9 | **One way to load dkd.** | There is a private-name loader (`pipeline/retry_policy.py:40-70`), a sys.modules/sys.path swap (`distributor.py:845-911`), and direct `from dkd…` imports (`runtime/direct.py:55-60`). | M | yes |
| 10 | **Deprecation register.** There is no "remove in X" marker anywhere. | Legacy shims with no end date: the mesh local bold-key reader (`mesh/backends/local.py:62-66,243-358`); the `linear:` block and `plane.spawn_cmd` migrations (`scaffold/upgrade.py:431-447,686`); the refinement legacy digest (`pipeline/refinement.py:21-316`, `LEGACY_HISTORY_LIMIT`); the pre-3.0 lane aliases (`scaffold/upgrade.py:881`, `RETIRED_DKD_ALIASES` via `pipeline/model_choice.py:112`). Record target versions (most → 4.0, with `pack add`). | S (register), M (removal at 4.0) | yes |
| 11 | **Test-suite runtime.** | `tests/.test-durations.json`: 4102 tests, 1180 s serial. Hotspots: `test_implement_engine.py` 188 s (one test 20.5 s: `test_save_attempt_takes_more_paths_than_fit_on_a_command_line`), `test_doctor.py` 110 s, `test_upgrade_refresh.py` 84 s, `test_auto_pipeline.py` 64 s, `test_configure.py` 53 s. 88 test files run a full `dkify init` (e.g. `test_doctor.py:32-36` with `--profile full`); `tests/conftest.py` has no session-scoped pristine-scaffold fixture. Cache one scaffold per (profile, agents) and copytree it per test. Item 4 also cuts the per-init cost. | M | yes |

## Dependencies: clean-up ↔ v3 phases

| Phase | Needs first | Why |
|---|---|---|
| (pre) | #444 (spec A003) | The vocabulary gates all code |
| **3.1 (#439)** | **#1 (init/upgrade/`--check` step tables)**, #5 (`harnesses.py` rename), #445, #424 (reserved `worktree_setup`), `normalize_command` non-`dk-` path | The app plan builder must be added to init, upgrade and `--check` together. With 800–950-line functions that is the riskiest edit in 3.1. `dkify harness` vs `harnesses.py` would be confusing. #233's per-agent frontmatter work overlaps. |
| **3.2 (#440)** | #8 (split packs), #9 (one dkd loader), #3 (redaction dedup), decide #368 ordering | `plugin.yaml` evolves `dk.pack.v1`, so it reuses the installer. Plugin runtimes are subprocess-based, not a sys.path import. The leak rule polices telemetry, so it needs one redaction path. #368 changes the wheel shape that plugins pin against. |
| **3.3 (#441)** | #4 (footprint; the Plane seeds are part of 441 itself), #1 (Plane steps in init/upgrade/configure), #11 (21 Plane test files re-plumbed; `test_plane.py` has 15 init calls) | |
| **3.4 (#442)** | 3.2 lock/marketplace; nothing else | |
| **3.5+ (#443)** | #10 (deprecation register → 4.0 removals), legacy `.dk-<slug>/` layout removal (#8), `harnesses.py` rename if not done in 3.1 | |
| independent (do any time) | #2, #6, #7, #11, and closing/merging the stale issues | No v3 coupling. #2/#3/#6 are prerequisites for #368 W1. |

## Close / merge summary

- **Close:** #245 (fixed by PR #339), #319 (tuning, not a bug; or fold into routing), #386 (after confirming no `pnpm -s <bin>` remains; grep found none in `templates/commands` or `src`).
- **Merge:**
  - 272, 281, 283 → #406 (dkd retry policy);
  - 280 + 282 (unsupported model params);
  - 274 + 279 (doctor and dkd load warnings);
  - 296 + 333 (run-state retention);
  - 361 → #231;
  - 390 → #311;
  - 224 + 225 (tagcheck CI);
  - 183 and 67 → #370/#372 (DK-OS auth/org replaces Carbon-era auth).
- **Re-scope:**
  - #246 → `dk-auto --interactive`, or close;
  - #263 → just the per-feature graph.json write;
  - #443 → add the legacy pack-layout removal;
  - #421 → relabel as a bug.
