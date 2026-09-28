# dkify src/dkify module inventory

LOC from wc -l on *.py. Class split is per-file (see rows.json); a package can mix classes.

| module | LOC | classes (LOC) | purpose | CLI | invoked by templates/hooks |
|---|---:|---|---|---|---|
| scaffold/ | 9815 | CORE 8493, BLOAT 791, OPTIONAL 531 | init/upgrade/manifest/refresh/context rendering; also ~800 LOC retire/legacy-hash compat and ~960 LOC of mesh/distributor/telemetry/plane/pack/store blocks inside init_steps/upgrade_steps | init, upgrade | yes: bodies/hooks call dkify upgrade/init/context refresh |
| pipeline/ | 8370 | OPTIONAL 7435, BLOAT 732, CORE 203 | implement/swarm/auto/conductor engines, gates, gitops, escalation, reviewer, refinement/clarification | implement, swarm, auto, conductor (+ imported by dkd) | yes: dk-implement, dk-swarm, dk-auto, dk-conductor, dk-clarify/analyze call dkify implement/swarm/auto |
| config/ | 5032 | CORE 3014, OPTIONAL 1216, BLOAT 802 | typed registry+resolver for config.yaml, qualified gates/distributor keys, OpenRouter refresh (runs at CLI startup), 3 migration modules | config, configure, (refresh on every command) | yes: dkify config set |
| mesh/ | 3522 | OPTIONAL 3263, BLOAT 259 | cross-project mesh: 4 backends (local/git/sqlite/http DK-OS), records, migration, reconciliation | mesh (14 leaves) | yes: dk-mesh body, SessionStart hook when enabled |
| telemetry/ | 2844 | OPTIONAL 2844 | consent-gated scrubbed telemetry: outbox, flush daemon, OTLP spans, journal | telemetry (7) | no |
| execution/ | 2558 | OPTIONAL 2558 | hosted/pinned ARC worker+server, DK-OS poster | none (python -m dkify.execution) | no |
| agents/ | 2403 | CORE 1865, OPTIONAL 538 | claude/codex/goose renderers (core); models.yaml lanes + headless runtime (optional) | agents | indirect (renders all surfaces) |
| doctor_checks/ | 2103 | OPTIONAL 1194, CORE 909 | doctor check registry; manifest/agents checks core, mesh/distributor/store/sessions/runtime/packs optional | doctor | yes: dkify doctor |
| graph/ | 1958 | CORE 1600, BLOAT 358 | tasks.md -> dk.graph.v1, waves/blast-radius/fingerprints; triage.py is speculative intent graphs | graph (13) | yes: dk-graph, dk-tasks, dk-swarm, dk-analyze |
| runtime/ | 1847 | OPTIONAL 1847 | spawn agent CLIs headless, dk.result.v1, direct API adapter | via implement/auto | indirect |
| store/ | 1622 | OPTIONAL 1363, BLOAT 259 | per-repo sqlite (.dk/dkify.sqlite) for runs/work/mesh/scores; localhost HTTP API; tailscale wrapper | store (11), models (3) | no (but init creates the db) |
| packs/ | 1537 | BLOAT 1537 | domain pack install/validate - deprecated, removal in 4.0 | pack (7) | pack bodies only |
| distributor.py | 1499 | OPTIONAL 1499 | control surface for vendored dkd multi-model dispatcher | distributor (12) | yes: dk-distribute, dk-allocate, dk-conductor |
| app_harness/ | 1289 | OPTIONAL 1289 | spec 015 app-owned harness/*.yaml discovery/validate/verify | harness verify | no |
| implement_cli.py | 1137 | OPTIONAL 1137 | CLI for implement + swarm engines | implement (8), swarm (2) | yes |
| tags/ | 1079 | CORE 588, OPTIONAL 257, BLOAT 234 | dk-tags.v1 model + check (core); budgets (ledger), md->yaml migrate | tag (4) | yes: tag-check hook, dk-tag |
| schemas/ | 872 | OPTIONAL 830, BLOAT 42 | JSON Schema export for 3 contracts | none (python -m) | no |
| marketplace/ | 848 | DEAD 848 | spec 016 stage 1 formats (index/lock/plugin/hash); no command; only constants pulled by scaffold/manifest | none | no |
| fleet.py | 794 | OPTIONAL 794 | dk.fleet.v1 cross-project state | fleet (9) | no |
| mcp/ | 728 | OPTIONAL 728 | hand-rolled stdio MCP server exposing project state | mcp (2) | configured as MCP server |
| check.py | 640 | CORE 640 | validate project setup | check | yes |
| ledger/ | 556 | OPTIONAL 556 | dk.run.v1 run ledger | via implement/auto | indirect (dkd imports it) |
| routing.py | 555 | OPTIONAL 555 | task/phase model routing | routing (2), distributor | indirect |
| auth.py | 518 | OPTIONAL 518 | credential profiles for hosted mesh/telemetry | auth (9) | dk-mesh: dkify auth login |
| namespace.py | 510 | OPTIONAL 510 | session-name vocabulary ~/.dk/namespace.yaml | namespace (9) | yes: session-name/session-end hooks |
| configure_steps.py | 501 | OPTIONAL 501 | interactive configure walk | configure, init --interactive | no |
| secrets.py | 467 | OPTIONAL 467 | dk.secrets.v1 credential declarations | secrets (4) | no |
| doctor.py | 464 | CORE 464 | doctor command | doctor | yes |
| auth_cli.py | 455 | OPTIONAL 455 | auth CLI | auth | see auth |
| operational_sync.py | 441 | OPTIONAL 441 | durable run receipts for enrolled checkouts | runs sync | no |
| configure_cli.py | 441 | OPTIONAL 441 | configure CLI | configure | no |
| migrate.py | 436 | BLOAT 436 | migrate from dk-cli 0.6.x to v1.0 | migrate | no |
| graph_cli.py | 431 | CORE 431 | graph CLI | graph | yes |
| oauth.py | 420 | OPTIONAL 420 | Clerk OAuth device/loopback | auth login | no |
| auto_cli.py | 416 | OPTIONAL 416 | auto CLI | auto (6) | yes: dk-auto |
| command_registry.py | 393 | CORE 393 | command-ID ownership registry (core+app harness) | commands | no |
| namespace_cli.py | 390 | OPTIONAL 390 | namespace CLI | namespace | yes (hooks) |
| local_worker.py | 373 | OPTIONAL 373 | opt-in leased local execution | worker (3) | no |
| commands.py | 346 | CORE 346 | command catalog + profiles | profile, commands | no |
| sessions.py | 334 | OPTIONAL 334 | live agent roster + lineage ledger | namespace roster/record | yes (hooks) |
| config_cli.py | 334 | CORE 334 | config get/set/explain | config (4) | yes |
| services.py | 324 | OPTIONAL 324 | machine-global Postgres + Metabase | services (6) | dk-plane only |
| fleet_cli.py | 321 | OPTIONAL 321 | fleet CLI | fleet | no |
| updater.py | 310 | OPTIONAL 310 | self-updater: staged wheels | fleet/upgrades | no |
| secrets_cli.py | 309 | OPTIONAL 309 | secrets CLI | secrets | no |
| attribution.py | 292 | CORE 292 | commit author/trailer from project | indirect (init/implement) | yes (attribution.md) |
| jev.py | 283 | OPTIONAL 283 | TypeSafe Jev semantic gate glue | indirect (check/init) | ships templates/scripts/typesafe (3.9k LOC py) |
| project_cli.py | 279 | BLOAT 279 | Carbon project/repository/execution-profile CLI | project (6), repository (2), execution-profile (4) | no |
| feature_sync.py | 270 | BLOAT 270 | dk.graph/stage-status publication (#400) | via runs | no |
| run_sync.py | 270 | OPTIONAL 270 | dk.run.sync.v2 contract | runs sync | no |
| task_sync.py | 270 | BLOAT 270 | certified task-sequence publication to Carbon | feature publish | no |
| attribution_policy.py | 257 | CORE 257 | detect repo forbidding trailers | indirect (init) | no |
| connect_cli.py | 249 | OPTIONAL 249 | sign in to MCP client | connect (2) | no |
| tags_cli.py | 244 | CORE 244 | tag CLI | tag | yes |
| dkos.py | 238 | OPTIONAL 238 | DK-OS v1 client | mesh/enroll | no |
| fleet_session.py | 232 | OPTIONAL 232 | checkout identity + heartbeats | fleet | no |
| enrollment.py | 228 | OPTIONAL 228 | DK-OS enrollment | mesh enroll | dk-mesh |
| credential_broker.py | 222 | BLOAT 222 | Carbon GitHub grants | auth github | no |
| oauth_listener.py | 207 | OPTIONAL 207 | loopback socket for OAuth | auth login | no |
| runs_cli.py | 207 | OPTIONAL 207 | Carbon run submission/lifecycle | runs (5) | no |
| agents_cli.py | 200 | CORE 200 | agent capability report | agents (3) | no |
| fidelity.py | 196 | BLOAT 196 | catalog acceptance contracts/evidence | fidelity (1) | no |
| dkd_runtime.py | 195 | OPTIONAL 195 | machine-local dkd provider venvs | distributor | no |
| upgrades_cli.py | 181 | OPTIONAL 181 | evaluate fixes across deployments | upgrades | no |
| pin.py | 179 | OPTIONAL 179 | project version pin enforced on every command | global callback | n/a |
| context_cli.py | 178 | CORE 178 | context refresh | context | yes |
| release_baseline.py | 167 | OPTIONAL 167 | installed provenance vs release manifest | pin/doctor | no |
| update_schedule.py | 144 | OPTIONAL 144 | per-user updater scheduling | fleet | no |
| profile.py | 138 | CORE 138 | install profile | profile (4) | yes |
| harnesses.py | 136 | OPTIONAL 136 | remote MCP target catalog | connect | no |
| cli.py | 119 | CORE 119 | typer root; imports all 40 groups eagerly | root | n/a |
| catalogue.py | 106 | OPTIONAL 106 | compare models to provider catalogue | distributor | no |
| command_bodies.py | 102 | CORE 102 | one instruction source per command (overrides) | commands show | yes |
| credential_store.py | 97 | OPTIONAL 97 | keyring/file credential store | auth | no |
| command_names.py | 93 | CORE 93 | canonical IDs + v1 wire translation | indirect | no |
| plugins.py | 89 | BLOAT 89 | dk.plugin.registration.v1 vocab, used only by schemas | none | no |
| conductor_cli.py | 86 | OPTIONAL 86 | conductor CLI | conductor (4) | yes: dk-conductor |
| routing_cli.py | 85 | OPTIONAL 85 | route previews | routing (2) | no |
| output.py | 80 | CORE 80 | --json writer | all | n/a |
| model_flags.py | 79 | OPTIONAL 79 | shared --force-model flags | implement/auto/distributor | no |
| dkd_loader.py | 71 | OPTIONAL 71 | load packaged dkd modules by file path | indirect (config!) | no |
| worker_cli.py | 71 | OPTIONAL 71 | foreground worker | worker | no |
| credential_broker_cli.py | 63 | BLOAT 63 | broker token handoff | auth github | no |
| control_plane.py | 61 | BLOAT 61 | Carbon provisioning client | project | no |
| feature_cli.py | 59 | BLOAT 59 | publish task sequences to Carbon | feature (2) | no |
| harness_cli.py | 58 | OPTIONAL 58 | harness verify | harness | no |
| deprecations.py | 47 | BLOAT 47 | removal schedule table | doctor | no |
| template_paths.py | 46 | CORE 46 | locate templates | indirect | n/a |
| launcher_ownership.py | 44 | OPTIONAL 44 | uv receipt parsing | doctor/updater | no |
| __init__.py | 24 | CORE 24 | banner/version | - | - |
| commands_cli.py | 18 | CORE 18 | commands show | commands | yes |
| local_worker_process.py | 14 | OPTIONAL 14 | local worker child | worker | no |
| __main__.py | 6 | CORE 6 | python -m dkify | - | - |

## Per-file classification

| file | LOC | class |
|---|---:|---|
| __init__.py | 24 | CORE |
| __main__.py | 6 | CORE |
| agents/__init__.py | 13 | CORE |
| agents/base.py | 388 | CORE |
| agents/claude.py | 631 | CORE |
| agents/codex.py | 170 | CORE |
| agents/goose.py | 663 | CORE |
| agents/models.py | 348 | OPTIONAL |
| agents/runtime.py | 190 | OPTIONAL |
| agents_cli.py | 200 | CORE |
| app_harness/__init__.py | 37 | OPTIONAL |
| app_harness/discover.py | 66 | OPTIONAL |
| app_harness/model.py | 61 | OPTIONAL |
| app_harness/plan.py | 233 | OPTIONAL |
| app_harness/validate.py | 357 | OPTIONAL |
| app_harness/verify.py | 535 | OPTIONAL |
| attribution.py | 292 | CORE |
| attribution_policy.py | 257 | CORE |
| auth.py | 518 | OPTIONAL |
| auth_cli.py | 455 | OPTIONAL |
| auto_cli.py | 416 | OPTIONAL |
| catalogue.py | 106 | OPTIONAL |
| check.py | 640 | CORE |
| cli.py | 119 | CORE |
| command_bodies.py | 102 | CORE |
| command_names.py | 93 | CORE |
| command_registry.py | 393 | CORE |
| commands.py | 346 | CORE |
| commands_cli.py | 18 | CORE |
| conductor_cli.py | 86 | OPTIONAL |
| config/__init__.py | 319 | CORE |
| config/batch.py | 278 | CORE |
| config/lane_migrate.py | 493 | BLOAT |
| config/layered.py | 200 | OPTIONAL |
| config/migrate.py | 143 | BLOAT |
| config/price_schema.py | 69 | OPTIONAL |
| config/qualified.py | 582 | OPTIONAL |
| config/refresh.py | 241 | OPTIONAL |
| config/registry.py | 788 | CORE |
| config/resolve.py | 455 | CORE |
| config/sparse_migrate.py | 166 | BLOAT |
| config/types.py | 753 | CORE |
| config/versioning.py | 124 | OPTIONAL |
| config/yaml_write.py | 421 | CORE |
| config_cli.py | 334 | CORE |
| configure_cli.py | 441 | OPTIONAL |
| configure_steps.py | 501 | OPTIONAL |
| connect_cli.py | 249 | OPTIONAL |
| context_cli.py | 178 | CORE |
| control_plane.py | 61 | BLOAT |
| credential_broker.py | 222 | BLOAT |
| credential_broker_cli.py | 63 | BLOAT |
| credential_store.py | 97 | OPTIONAL |
| deprecations.py | 47 | BLOAT |
| distributor.py | 1499 | OPTIONAL |
| dkd_loader.py | 71 | OPTIONAL |
| dkd_runtime.py | 195 | OPTIONAL |
| dkos.py | 238 | OPTIONAL |
| doctor.py | 464 | CORE |
| doctor_checks/__init__.py | 99 | CORE |
| doctor_checks/agents.py | 485 | CORE |
| doctor_checks/distributor.py | 200 | OPTIONAL |
| doctor_checks/manifest.py | 325 | CORE |
| doctor_checks/mesh.py | 229 | OPTIONAL |
| doctor_checks/packs.py | 238 | OPTIONAL |
| doctor_checks/runtime.py | 288 | OPTIONAL |
| doctor_checks/sessions.py | 178 | OPTIONAL |
| doctor_checks/store.py | 61 | OPTIONAL |
| enrollment.py | 228 | OPTIONAL |
| execution/__init__.py | 1 | OPTIONAL |
| execution/__main__.py | 3 | OPTIONAL |
| execution/cli.py | 85 | OPTIONAL |
| execution/contract.py | 416 | OPTIONAL |
| execution/limited.py | 58 | OPTIONAL |
| execution/poster.py | 394 | OPTIONAL |
| execution/process_guard.py | 178 | OPTIONAL |
| execution/resources.py | 135 | OPTIONAL |
| execution/server.py | 520 | OPTIONAL |
| execution/worker.py | 768 | OPTIONAL |
| feature_cli.py | 59 | BLOAT |
| feature_sync.py | 270 | BLOAT |
| fidelity.py | 196 | BLOAT |
| fleet.py | 794 | OPTIONAL |
| fleet_cli.py | 321 | OPTIONAL |
| fleet_session.py | 232 | OPTIONAL |
| graph/__init__.py | 60 | CORE |
| graph/build.py | 489 | CORE |
| graph/declarations.py | 324 | CORE |
| graph/fingerprint.py | 276 | CORE |
| graph/model.py | 348 | CORE |
| graph/render.py | 103 | CORE |
| graph/triage.py | 358 | BLOAT |
| graph_cli.py | 431 | CORE |
| harness_cli.py | 58 | OPTIONAL |
| harnesses.py | 136 | OPTIONAL |
| implement_cli.py | 1137 | OPTIONAL |
| jev.py | 283 | OPTIONAL |
| launcher_ownership.py | 44 | OPTIONAL |
| ledger/__init__.py | 47 | OPTIONAL |
| ledger/schema.py | 187 | OPTIONAL |
| ledger/store.py | 322 | OPTIONAL |
| local_worker.py | 373 | OPTIONAL |
| local_worker_process.py | 14 | OPTIONAL |
| marketplace/__init__.py | 7 | DEAD |
| marketplace/hashing.py | 64 | DEAD |
| marketplace/index.py | 281 | DEAD |
| marketplace/lock.py | 168 | DEAD |
| marketplace/plugin.py | 328 | DEAD |
| mcp/__init__.py | 145 | OPTIONAL |
| mcp/server.py | 160 | OPTIONAL |
| mcp/tools.py | 423 | OPTIONAL |
| mesh/__init__.py | 138 | OPTIONAL |
| mesh/backends/__init__.py | 154 | OPTIONAL |
| mesh/backends/base.py | 163 | OPTIONAL |
| mesh/backends/git.py | 189 | OPTIONAL |
| mesh/backends/http.py | 625 | OPTIONAL |
| mesh/backends/local.py | 487 | OPTIONAL |
| mesh/backends/sqlite.py | 446 | OPTIONAL |
| mesh/cli.py | 709 | OPTIONAL |
| mesh/migration.py | 123 | BLOAT |
| mesh/reconciliation.py | 136 | BLOAT |
| mesh/records.py | 352 | OPTIONAL |
| migrate.py | 436 | BLOAT |
| model_flags.py | 79 | OPTIONAL |
| namespace.py | 510 | OPTIONAL |
| namespace_cli.py | 390 | OPTIONAL |
| oauth.py | 420 | OPTIONAL |
| oauth_listener.py | 207 | OPTIONAL |
| operational_sync.py | 441 | OPTIONAL |
| output.py | 80 | CORE |
| packs/__init__.py | 1315 | BLOAT |
| packs/validate.py | 222 | BLOAT |
| pin.py | 179 | OPTIONAL |
| pipeline/__init__.py | 37 | OPTIONAL |
| pipeline/advise.py | 193 | OPTIONAL |
| pipeline/auto.py | 1235 | OPTIONAL |
| pipeline/clarification.py | 189 | BLOAT |
| pipeline/conductor.py | 143 | OPTIONAL |
| pipeline/escalation.py | 638 | OPTIONAL |
| pipeline/findings.py | 211 | OPTIONAL |
| pipeline/gate_presets.py | 122 | OPTIONAL |
| pipeline/gates.py | 405 | OPTIONAL |
| pipeline/gitops.py | 745 | OPTIONAL |
| pipeline/implement.py | 2046 | OPTIONAL |
| pipeline/interactive.py | 369 | OPTIONAL |
| pipeline/liveness.py | 136 | OPTIONAL |
| pipeline/model_choice.py | 211 | OPTIONAL |
| pipeline/refinement.py | 387 | BLOAT |
| pipeline/retry_policy.py | 24 | BLOAT |
| pipeline/reviewer.py | 399 | OPTIONAL |
| pipeline/stage.py | 203 | CORE |
| pipeline/swarm.py | 448 | OPTIONAL |
| pipeline/triage.py | 132 | BLOAT |
| pipeline/worktree_setup.py | 97 | OPTIONAL |
| plugins.py | 89 | BLOAT |
| profile.py | 138 | CORE |
| project_cli.py | 279 | BLOAT |
| release_baseline.py | 167 | OPTIONAL |
| routing.py | 555 | OPTIONAL |
| routing_cli.py | 85 | OPTIONAL |
| run_sync.py | 270 | OPTIONAL |
| runs_cli.py | 207 | OPTIONAL |
| runtime/__init__.py | 1 | OPTIONAL |
| runtime/agent_process.py | 738 | OPTIONAL |
| runtime/direct.py | 135 | OPTIONAL |
| runtime/invoke.py | 593 | OPTIONAL |
| runtime/local_context.py | 82 | OPTIONAL |
| runtime/result.py | 298 | OPTIONAL |
| scaffold/__init__.py | 2 | CORE |
| scaffold/artifacts.py | 981 | CORE |
| scaffold/command_migration.py | 139 | BLOAT |
| scaffold/command_release_hashes.py | 27 | BLOAT |
| scaffold/context.py | 1185 | CORE |
| scaffold/env.py | 46 | CORE |
| scaffold/init.py | 777 | CORE |
| scaffold/init_steps.py | 902 | CORE |
| scaffold/makefiles.py | 291 | CORE |
| scaffold/manifest.py | 492 | CORE |
| scaffold/owned.py | 131 | CORE |
| scaffold/prompts.py | 370 | OPTIONAL |
| scaffold/refresh.py | 632 | CORE |
| scaffold/rehome.py | 154 | CORE |
| scaffold/retire_targets.py | 179 | BLOAT |
| scaffold/retired_hashes.py | 181 | BLOAT |
| scaffold/retired_scaffold_hashes.py | 33 | BLOAT |
| scaffold/retirement.py | 232 | BLOAT |
| scaffold/runtime_setup.py | 161 | OPTIONAL |
| scaffold/safe_paths.py | 19 | CORE |
| scaffold/stack.py | 378 | CORE |
| scaffold/upgrade.py | 128 | CORE |
| scaffold/upgrade_steps.py | 2375 | CORE |
| schemas/__init__.py | 830 | OPTIONAL |
| schemas/__main__.py | 42 | BLOAT |
| secrets.py | 467 | OPTIONAL |
| secrets_cli.py | 309 | OPTIONAL |
| services.py | 324 | OPTIONAL |
| sessions.py | 334 | OPTIONAL |
| store/__init__.py | 5 | OPTIONAL |
| store/cli.py | 381 | OPTIONAL |
| store/db.py | 164 | OPTIONAL |
| store/http.py | 107 | BLOAT |
| store/models_review.py | 123 | BLOAT |
| store/runs.py | 381 | OPTIONAL |
| store/tailscale.py | 29 | BLOAT |
| store/work.py | 432 | OPTIONAL |
| tags/__init__.py | 61 | CORE |
| tags/budgets.py | 257 | OPTIONAL |
| tags/check.py | 169 | CORE |
| tags/migrate.py | 234 | BLOAT |
| tags/model.py | 358 | CORE |
| tags_cli.py | 244 | CORE |
| task_sync.py | 270 | BLOAT |
| telemetry/__init__.py | 25 | OPTIONAL |
| telemetry/cli.py | 445 | OPTIONAL |
| telemetry/consent.py | 129 | OPTIONAL |
| telemetry/events.py | 138 | OPTIONAL |
| telemetry/exporter.py | 213 | OPTIONAL |
| telemetry/flush.py | 527 | OPTIONAL |
| telemetry/journal.py | 206 | OPTIONAL |
| telemetry/otlp.py | 40 | OPTIONAL |
| telemetry/outbox.py | 329 | OPTIONAL |
| telemetry/probes.py | 34 | OPTIONAL |
| telemetry/project.py | 115 | OPTIONAL |
| telemetry/remote.py | 103 | OPTIONAL |
| telemetry/spans.py | 236 | OPTIONAL |
| telemetry/validate.py | 223 | OPTIONAL |
| telemetry/verify_live.py | 81 | OPTIONAL |
| template_paths.py | 46 | CORE |
| update_schedule.py | 144 | OPTIONAL |
| updater.py | 310 | OPTIONAL |
| upgrades_cli.py | 181 | OPTIONAL |
| worker_cli.py | 71 | OPTIONAL |

## LOC split (src/dkify, 69,522 lines)
CORE 21,077 (30.3%) | OPTIONAL 40,591 (58.4%) | BLOAT 7,006 (10.1%) | DEAD 848 (1.2%).
CORE includes ~960 LOC of optional-feature functions inside scaffold/{upgrade_steps,init_steps,init,context,artifacts}.py and 3,014 LOC of config/ core; a truly lean core is ~15-17k.
Transitive import closure of init+upgrade+check+tag+context+commands+profile: 168 modules / 53,737 LOC (77% of src).

## CLI
40 top-level entries, 178 leaf commands (1 hidden). Largest: mesh 14, graph 13, distributor 12, store 11, auth 9, fleet 9, namespace 9, implement 8, pack 7, telemetry 7.
Commands referenced by any rendered body/hook/script: init, upgrade, check, doctor, context refresh, config set/validate, tag check/list/render/migrate, commands show, graph *, implement *, swarm *, auto *, distributor run/allocate/status/route/sync-models, mesh *, auth login, namespace name/resolve/record, services up/psql/provision. Never referenced: telemetry, store, models, fleet, secrets, connect, project, repository, execution-profile, feature, routing, fidelity, runs, harness, worker, upgrades, migrate, configure, agents, profile (only docs), mcp (config only).
Timing: `dkify --help` 0.18s (import 85ms); `dkify check` 5.9s on this repo. With OPENROUTER_API_KEY set, config/refresh.maybe() makes a 5s-timeout network call at startup for most mutating commands.

## templates/ (795 files, 6.2 MB)
| dir | files | bytes |
|---|---:|---:|
| packs/ | 460 | 2,411,382 (33,101 py LOC; deprecated) |
| scaffold-distributor/ | 141 (incl. pycache) | 1,207,519 (11,885 py LOC dkd) |
| scripts/ | 33 | 241,423 (typesafe/ = 3,981 py LOC) |
| scaffold-orchestrate/ | 53 | 233,078 (plane; 4,056 py LOC non-test) |
| scaffold-runtime-base/ | 21 | 196,098 (2,276 py LOC) |
| commands/ | 39 | 168,003 |
| scaffold/ | 37 | 138,363 |
| scaffold-make/ | 3 | 19,232 |
| assets/ | 1 | 15,449 |
| mesh-coordinator/ | 4 | 8,839 |
| services/ | 1 | 1,652 |
Vendored dkd tests live in tests/dkd/ (70 files, 11,514 LOC); templates/scaffold-distributor/tests holds only __pycache__. Plus tests/test_distributor*.py 3,730 LOC.
Tests overall: 87,476 LOC (more than src).

## Duplication
- tasks.md row parsers (7): graph/build.parse_tasks, graph/fingerprint.parse_rows, pipeline/implement._TASK_LINE/_ROW_PREFIX_RE (reused by store/work.py), pipeline/stage._ROW, dkd/tasks.parse_tasks_md (+ packaged_dkd_module("tasks") in config/qualified), scaffold-orchestrate/plane/local/artifacts._parse_tasks, scripts/typesafe/dk_jev.py _ROW; plus bash in common.sh.
- atomic write: mesh/backends/local._atomic_write, telemetry/outbox._atomic_write, dkd/fsutil.atomic_write, plus ad-hoc tempfile+os.replace in auth.py, config/sparse_migrate.py, marketplace/lock.py, updater.py, local_worker.py, dkd_runtime.py, mesh/backends/http.py.
- dkd loaders (4 paths): dkd_loader.packaged_dkd_module, pipeline/retry_policy (compat shim re-exporting it), distributor.dkd_config_modules/_dkd_binary, config/qualified._dkd/_packaged_tasks, dkd_runtime (provider venvs).
- config layers: config/{registry,types,resolve,layered,qualified,batch,yaml_write,versioning,price_schema,refresh} + 3 migrators, configure_cli/configure_steps, and dkd's own config.py/layered.py/layered_io.py.
- Control-plane clients: Carbon (control_plane, credential_broker, task_sync, feature_sync, runs_cli) and DK-OS (dkos, enrollment, operational_sync, run_sync, mesh/backends/http, execution/poster).
