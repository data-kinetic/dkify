# dkify / DK-OS / dkav3 alignment review

**Date**: 2026-10-21

**Inputs**: `dkos-intent-sync.md` (owner-supplied local draft), `strategic-proposition.md` (owner-supplied local draft)

**Scope**: Source/contract review and the reported dashboard bug. No sibling repository, deployment, identity, telemetry setting or installed CLI was changed. The input drafts are preserved.

The proposition has a credible foundation in local enforcement, task verification, worktree execution and inspectable evidence. Both drafts overstate the completed local-to-cloud loop. Treat them as historical ambitions, update their implementation status, and add dkav3 as an explicit third delivery track before using them as launch copy or an execution plan.

## Review baseline

| Repository | Revision inspected | Qualification |
|---|---|---|
| dkify-v3 | `3655b281e9a387d3467639eb4d01cb9712e245fa`, main, version 3.10.1 | Baseline before this review/fix; draft references to 3.8.1 → 3.9.0 are historical |
| dk-os | `cfe04d169123dccd7c44053615136c042815b0f5`, main | Actual API, transport, migrations, consumer pins and held task rows inspected |
| dk-alchemy-v3 | `a21860d3cdc7d529a4422a0b4ae745100479f8e1`, branch `006-shadow-selection` | Main/origin-main is `f4cf7048f8b95f8e2fc90a4a204f2d5e9b744843`; the platform contract, app implementation, registry guide and tenant rows used here have no main→HEAD diff |

These are local checkout observations. No fresh remote fetch, live API journey, production mail delivery, cluster probe or sibling full-suite rerun was performed. Task checkpoints can lag source; their unchecked rows establish missing recorded evidence, not proof that no operator has ever performed an action.

## Capability coverage

| Draft capability | dkify today | dk-os today | Remaining gap |
|---|---|---|---|
| Local Status UI | Generates offline HTML and JSON; localhost polling refreshes data | Writes optional baseline/advisory seam files through dkify-ops | Screenshot promises exceed recorded fields; bind failure fixed in this task |
| Email + telemetry | Local core works without registration; CLI exports a digest | Register/verify/revoke and opted-in ingest implemented | Flags off in shipped overlays; public ingress, SES and launch evidence held |
| Session-end usage | Task-attempt capture/export; observed transcript data or explicit unknowns | Detached session-end pull, durable queue/cursors, sync | Not measurement of every arbitrary agent session; live round-trip evidence still needed |
| Local heal | `heal --patch FILE` or matching recipe, isolated full verification, explicit `--apply` | Heal schema vendored | No built-in recipes; ingestion/distribution deferred |
| Cloud repair | Run failure bundles/signatures exist locally | `/v1/run-issues` deferred; hosted v3 remains disabled | Cannot promise a one-command local-failure-to-cloud-PR path |
| Incident feedback | Local incident export, doctor/dashboard advisory readers | Incidents + platform-authored advisory APIs implemented | Release advisory seeding and live first-sync proof remain unrecorded |
| Community model benchmarks | Optional `dk.benchmarks.v1` reader, local history | Thresholded cohort publication implemented | Field coverage, measurement scope and cohort matching limit meaningful comparisons |
| Tag dictionary | Nine packaged entries including `PLATFORM_PIN`; local fixtures/self-test | Central dictionary and synthesis deferred | App-specific proof remains necessary; consumer catalog adoption is incomplete |
| Constitution | Local selection, recommendations/scoring; optional fleet file reader | Central impact engine deferred | No validated fleet impact feed or causal efficiency proof |
| Platform deployment | App validation, pin/compat/updater templates shipped | Exact-SHA verdict producer exists; no `.dk/app.toml` or `.dk/platform/` cache | dkav3 enrollment, App wiring and first observed staging deployment held |

## Prioritized gaps and closure evidence

### G1 — P0 for a connected launch: implemented endpoints are not a live service

The sync brief calls the P0 endpoints launch-ready; the strategy makes the email/benchmark exchange part of day one. dk-os explicitly sets both `DKOS_COMMUNITY_AVAILABLE` and `DKOS_TELEMETRY_AVAILABLE` to `"false"` in staging and production. The local bring-up/regression tasks T024/T025 are unchecked; public deployment T027 and SES T033 are held. Do not infer public availability from controllers, main merges or an existing hostname.

**Owner / close**: dk-os and Nick/operator. Finish 018's local journey, deployed-revision/flags/DNS/TLS/RLS proof, capture-to-real SES verification, opt-out/revoke tests and first accepted run readback. Until then show local functionality and mark connected features as pending. Evidence: [018 tasks](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/.dk/specs/018-prelaunch-telemetry-and-constitution/tasks.md#L68), [staging switches](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/k8s/overlays/staging/api/patch-launch-switches.yaml#L13), [production switches](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/k8s/overlays/prod/api/patch-launch-switches.yaml#L13).

### G2 — P0 for dkav3 deployment: the third track is missing

The two-repo plan omits the platform that owns placement, namespace policy, image digests and deployment. dkify C8a–C8d shipped in 3.10.0; that is distinct from dk-os adopting them. dk-os's tooling pin is still 3.9.1, its `.dk/app.toml` and platform cache are absent, and dkav3's dk-os row has no workload/verdict policy. The old `.gitops/` applications remain dormant. dk-os's existing PostgreSQL 18 CI and verdict producer do not prove an app-contract deployment.

**Owner / close**: dk-os C10 (`dk-os#164`), dkav3 007 T045/T033/T035, Nick for the recorded operator steps. Declare the app, adopt a reviewed native producer/required-run policy, pin immutable platform assets, record image digests plus current/next compatibility, issue scoped App credentials, then observe the exact commit's reviewed updater PR and Argo Healthy/Synced staging result. Production retains the changed-component coverage and 24-hour soak requirements. Keep the existing applications until the first pull deploy succeeds. App review bypass has additional unresolved write-scope/fresh-base prerequisites; it is not needed to pretend a manually reviewed deployment is automatic. Evidence: [cross-repo C8/C10](https://github.com/data-kinetic/dk-alchemy-v3/blob/f4cf7048f8b95f8e2fc90a4a204f2d5e9b744843/.dk/specs/007-pull-based-apps/contracts/cross-repo.md#L7), [platform contract](https://github.com/data-kinetic/dk-alchemy-v3/blob/f4cf7048f8b95f8e2fc90a4a204f2d5e9b744843/docs/platform-contract.md#L1), [deployment policy](https://github.com/data-kinetic/dk-alchemy-v3/blob/f4cf7048f8b95f8e2fc90a4a204f2d5e9b744843/docs/deployment-and-promotion.md#L1), [consumer pin](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/.github/dkify-tools.json#L8).

### G3 — P1: the advertised benchmark columns cannot all be populated

The brief promises first-pass rate, cost/task and model/lane comparisons from opt-in data. `dk.telemetry-digest.v1` has neither attempt number nor cost; dk-os `storedMetrics()` therefore stores neither. The aggregate needs `attempt = 1` for first-pass rate and a cost field for cost/task, leaving these community metrics null. Conversely, full `dk.run.v3` lacks lane and stack, so dk-os deliberately puts those records in `unknown` cohorts (#747). At least ten contributors per cohort are required, so a new community has a legitimate cold start with no baseline.

There are comparison-quality limits too: dkify picks the most-contributed model per stack/lane, rather than matching the local model; headline baseline rates combine available cohorts; local history is not filtered to the published baseline's window. Local lane success is success across attempts, while the adjacent baseline is first-pass success. These are different measures, not a controlled model comparison. Claude transcript capture is implemented; the code does not establish equivalent Codex/OMP usage coverage. A cache percentage or zero observed compactions cannot prove MEMHY caused an efficiency gain.

**Owner / close**: dkify usage/report + dk-os analytics/contracts. Either narrow launch columns to observable measures, or version the missing fields and replay new contract vectors across both sides. Define task/attempt units, model/stack/window matching, denominators, measured/missing coverage, pricing provenance and minimum sample rules. Test null and below-threshold displays. Evidence: [digest producer](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/usage.py#L1035), [transcript capture](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/usage.py#L594), [local metrics](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/report.py#L292), [baseline selection](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/report.py#L917), [stored digest metrics](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/apps/api/src/community/telemetry.service.ts#L108), [cohort aggregation](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/packages/database/prisma/migrations/0022_benchmark_cohort_labels/migration.sql#L122).

### G4 — P1: local repair validation exists; automatic repair and fleet learning do not

`heal.py` explicitly says dkify does not write the fix. `BUILTIN_RECIPES` is empty. Without a supplied patch or matching external recipe, heal returns a precondition error; it does not spawn a repair agent. Green verification writes `heal.json` and retains a commit; landing requires `--apply`. dkify-ops pulls usage export/digest and incidents, with no heal upload command in that pull table. dk-os lists heal ingestion/recipe distribution and run-issue repair as deferred D-US6/D-US7. Generic failure evidence is not the full claimed cloud loop.

**Owner / close**: dkify agent workflow, dk-os/dkify-ops. Demo the existing explicit patch→isolated verify→apply path honestly. Make fleet ingestion, recipe trust/versioning/revocation, delivery, provenance and an actual cloud repair journey separate accepted work with replay tests. A green configured gate is evidence about those checks, not mathematical proof of arbitrary program correctness. Evidence: [healer](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/heal.py#L1), [pull commands](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/python/dkify-ops/src/dkify_ops/dkify_pull.py#L58), [deferred scope](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/.dk/specs/018-prelaunch-telemetry-and-constitution/spec.md#L151).

### G5 — P1: privacy and adoption wording conflict with the actual boundaries

The strategy says rung one gives DK-OS every adopter's verified email. Local installation and use need no registration, so this cannot be a complete adopter census. The implemented consent says member telemetry is **pseudonymous**, linked by a token digest; published thresholded aggregates are anonymous. The drafts conflate these. A secret-redacted patch can still contain proprietary source, so future heal upload cannot inherit a blanket promise of "never source code or prompts."

The proposed "give-to-get" entitlement is also not enforced by the baseline read path: a verified community token can fetch `/v1/community/benchmarks`, and dkify-ops's baseline client does not require `telemetry == anonymized`. Registration and telemetry contribution are distinct. Do not promise that contribution uniquely unlocks access without an explicit product decision and matching server/CLI tests.

**Owner / close**: product + dk-os consent/transport. State registration is optional, identify exactly which registered events are observable, use the implemented consent wording and version, decide the entitlement wording, and keep metrics-only consent separate from future source-bearing repair uploads. Complete the recorded notice/erasure launch evidence; 018's Stage 4 checkpoint also records an ingest/erasure concurrency concern, which needs explicit disposition before claiming complete concurrent erasure. This is a contract/implementation review, not legal approval. Evidence: [CLI consent and identity storage](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/python/dkify-ops/src/dkify_ops/community.py#L47), [baseline client](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/python/dkify-ops/src/dkify_ops/benchmarks.py#L164), [baseline route](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/apps/api/src/community/benchmarks.controller.ts#L112), [privacy decision D174](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/.dk/memory/decisions.md#L52), [heal contract](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/schemas/contracts/dk.heal.patch.v1.md#L23), [018 checkpoint](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/.dk/specs/018-prelaunch-telemetry-and-constitution/stage-status.md#L1).

### G6 — P1: rewrite the transport, identity and compatibility contract details

Use the contract correction table below instead of the sync brief's hypothetical examples. In particular, the aggressive v1/v2 purge conflicts with dk-os owner decision D166: its hosted v2 and run-sync v2 paths remain supported. Do not remove them to make the draft true. The sync brief also calls itself seven capabilities but adds an eighth constitution capability; scope labels should track the accepted P0 versus deferred stories.

**Owner / close**: document owners + contract maintainers. Link to frozen schema owners, pins and vectors rather than copying invented wire examples. Reconcile stale "no producer exists" wording in dkify's heal contract and stale 018 stage/release checkpoints against source and merge evidence. Seed the release advisories in the still-unchecked T030; a fixed local incident SHA is not the server-authored first fixed release. Evidence: [seam](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/.dk/specs/018-prelaunch-telemetry-and-constitution/contracts/dkify-seam.md#L1), [D166](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/.dk/memory/decisions.md#L99), [advisory reader](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/report.py#L871).

### G7 — P1: a fixture-tested dictionary does not replace application-specific proof

The initial eight-tag dictionary is shipped; `PLATFORM_PIN` makes nine now, not the strategy's inconsistent eight/twelve. Several rules are deliberately narrow: TYPED is warning-level and checks single-line Python returns; ZVAL/IDMPT look for at least one matching pattern in a scoped file set. They do not prove every handler is validated or idempotent. dk-os has stronger repository-specific checks, and dkav3 requires planted failures/selftests for its real policies. Central synthesis and registry updates remain D-US9; dk-os 020 T030 still waits on catalog/proven_by work (#759).

**Owner / close**: dkify catalog + dk-os/dkav3 policy owners. Promise reusable starting rules and fixtures, retain the stronger app gates until replacement proof covers each one, and do not silently substitute a generic grep for behavioral controls. Dictionary display currently lists active/source state; it does not run fixture selftests on each dashboard poll. Evidence: [dictionary](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/share/data/tags.toml#L1), [dashboard reader](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/report.py#L935), [consumer adoption hold](https://github.com/data-kinetic/dk-os/blob/cfe04d169123dccd7c44053615136c042815b0f5/.dk/specs/020-fast-validated-delivery/tasks.md#L77), [dkav3 conventions](https://github.com/data-kinetic/dk-alchemy-v3/blob/f4cf7048f8b95f8e2fc90a4a204f2d5e9b744843/AGENTS.md#L98).

### G8 — P1: launch visuals assert evidence the dashboard does not carry

The shipped dashboard is useful and live through localhost polling. Its assumptions are text extracted from spec sections, not requirement-to-task verification records. Its dictionary rows do not prove live control/violation checks. `_versions()` calls an existing ops directory "connected" without proving a healthy server; compaction records may be unknown. Baselines are cached session refreshes, not a live fleet stream. The drafts' verified-assumption links, automatic recipe sharing, fleet impact scores and causally proven cache gains exceed these fields. Declared file ownership and graph scheduling reduce overlap; they cannot guarantee the absence of every runtime conflict.

**Owner / close**: dkify UI + launch owner. Capture the current UI using a disclosed synthetic fixture or an observed run; label mock values, missing measurements, baseline time/model and optional connections. Use actual declared graph/gate evidence in the demo. Keep absolute local `.archify/` image references out of public copy and create approved portable launch assets. Evidence: [assumptions/versions/hygiene readers](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/report.py#L882), [status composition](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/report.py#L944), [lane table and comparison labels](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/src/dkify/share/templates/dashboard.html#L420).

### G9 — P1: the competitor teardown needs replacement before publication

The unsourced star counts, prices, universal exclusions and "fatal blind spots" are not a supportable current comparison. Primary sources now document Kiro CLI and event-driven hooks, Spec Kit runtime events/extension hooks, and GSD parallel execution waves. This does not establish equivalence to dkify's particular controls; it does defeat broad "IDE-only"/"prompt-only" positioning. BMAD context-bloat and universal cache-efficiency claims need an actual comparative workload, version and measurement method.

**Owner / close**: launch/positioning owner. Replace the table with dated, reproducible scenarios: declared-file scheduling, failed-check rollback, evidence retention, hook activation and CI behavior. Remove unsupported numerical superiority and exclusivity claims. Primary references checked 2026-10-21: [Kiro hooks](https://kiro.dev/docs/hooks/), [Spec Kit extension/runtime events](https://github.com/github/spec-kit/blob/main/docs/reference/extensions.md), [GSD architecture/waves](https://github.com/gsd-build/get-shit-done/blob/main/docs/ARCHITECTURE.md). No star-count or pricing update is asserted here.

### G10 — P0 for public release: repository readiness is a separate launch gate

The strategy jumps from code merges to Product Hunt assets. Existing [intent 017](https://github.com/data-kinetic/dkify/blob/3655b281e9a387d3467639eb4d01cb9712e245fa/.dk/intents/017-public-readiness-and-repository-cleanup.md) explicitly retains publication work: licensing/rights, public install without private access, history/artifact review, CI trust, packaging identity and documentation. This checkout has MIT metadata but no root LICENSE or SECURITY.md. Removal of working inputs in #821 does not close those items or authorize visibility changes. The current no-wheel/no-GitHub-Release rule remains; dkav3's own immutable platform release policy is separate.

**Owner / close**: dkify maintainers + Nick. Execute the public-readiness workstreams with evidence and publish only approved assets. Replace the old "merge 674 into 3.9.0" launch checklist with current completed/pending rows; that code is already present in 3.10.1. Do not treat this review as release or visibility approval.

## Contract corrections for the sync brief

| Draft example | Current source-backed contract |
|---|---|
| dkify pushes telemetry/heals to DK-OS | dkify exports locally; dkify-ops is the uploader. Future heal transport remains deferred. |
| Core reads `~/.dk/ops/benchmarks.json` and recipes | Read `<connection root>/.dk/runs/ops/` through `config.ops_dir(project)`; worktrees use the main checkout's connection root. Machine state is private to dkify-ops. |
| Email/token in `~/.dk/identity.json` | dkify-ops identity at `~/.dk/ops/community/identity.json`; token only in OS keychain; repo `community.json` holds opt-in/reference data. |
| `dkify register` / implicit init registration | `dkify ops community register`, `verify`, `enable`, `disable`, `forget`; local core remains usable without it. |
| `[telemetry] mode = "anonymized"` | Per-repo `community.json` contains `telemetry: "anonymized"` or `"off"`; wire mode name does not make member records anonymous. |
| Baseline `{cohort, baseline: {lanes}}` | Wire `dk.benchmarks.v1` has `cohorts[]`, `threshold`, window and generation time; the dashboard transforms it internally. |
| One baseline endpoint for all users | Connected scope: `/v1/benchmarks/baseline`; verified community token: `/v1/community/benchmarks`. Baseline reads do not enforce telemetry contribution. |
| Local `dk.dkify-incident.v1` uploaded directly | Export `dk.incident.v1`; advisories are `dk.incident.advisories.v1` keyed by fingerprint, with server-authored release `fixed_in`. |
| Heal examples include `error_norm`, `fix_kind`, `patch_ast_pattern` | Use the frozen schema's `normalised_error`, `remediation_summary`, optional `redacted_patch` and `validation_proof`; undeclared fields are refused. |
| `dk.run.v3` is anonymous community telemetry | Full connected run sync and allowlisted `dk.telemetry-digest.v1` are separate contracts/consent paths. |
| Usage API/central constitution/tag registry present at launch | Accepted 018 D-US8/D-US9/D-US10 defer these; local readers are not server implementations. |
| `dk.app-harness.v1` covers deployment | Agent operation harness contracts and `dkav3.app.v1`/platform pin/`dkav3.verdict.v1` are separate layers. |
| Remove residual v2 paths | D166 explicitly preserves active hosted/run-sync compatibility; tooling and E2B runner pins move independently. |

## Recommended execution order

1. **Local release/demo** — use shipped enforcement, explicit local repair, worktree scheduling and the real dashboard. Apply this bind fix, qualify measurements, and close intent 017's public-readiness bar before a public launch.
2. **Connected P0** — finish dk-os 018 T024/T025; reconcile contracts/checkpoints and consent; complete the held public reachability, SES, advisory and round-trip evidence. If using dkav3 for deployment, C10/policy/App/staging prerequisites precede this rollout.
3. **Comparable benchmarks** — first make the metric definitions and missing fields sufficient; then collect thresholded cohorts and show model/window/coverage. Publish a measured report when the data supports it.
4. **Repair and policy services** — separate features for consented heal ingestion/recipes, governed cloud repair, central dictionary synthesis and constitutional recommendations. Retain the active v2 fallback until its replacement has the required proof.

Suggested current positioning: **"dkify gives coding agents a spec-driven workflow with scoped worktree execution, verification gates and a local evidence dashboard. Optional DK-OS services connect team delivery and telemetry; dkav3 governs platform deployment."** Qualify the availability of the connected capabilities alongside this sentence.

## Dashboard incident result

The reported command binds `127.0.0.1:8765` by default. Another listener causes `ThreadingHTTPServer` construction to raise `OSError`, which previously reached the CLI's generic bug handler (exit 70, traceback and incident). This task catches that startup error locally, emits a human/NDJSON error with the requested address and `--port 0` remedy, and returns exit 2 before browser launch. It does not kill, reuse or attach to the existing listener.

Immediate workaround for the installed version:

```bash
dkify dashboard --serve --open --port 0
```

The fix is in this checkout; use `uv run dkify ...` to exercise it before a normal installation update. No version bump or installed-tool replacement is included.

Validation: a real held socket reproduced Errno 48 in both CLI modes before the fix; both regressions pass after it. The OS-selected socket test proves the browser gets the bound port and Ctrl-C releases the socket; the existing HTTP refresh/redirect test remains green. Focused dashboard/report tests and the non-timing budget tests passed. `dkify --json check` passed (config/sync/graph/harness; tags and model legitimately skip under this repo's configuration). T001's native verification run `20261021T051551-9b0122` passed the full configured gate: 3,422 tests in 155.17 seconds; fix/review commit `121378ea16afc315b08e1bdaa3ecb3d350b5707c`. Usage was unmeasured (`no-session-id`). The final documentation commit records the spec, plan and completed verification evidence.
