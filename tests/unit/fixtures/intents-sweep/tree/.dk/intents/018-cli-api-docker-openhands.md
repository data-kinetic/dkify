---
id: "018"
title: "CLI submissions produce verified work through Docker and OpenHands"
kind: "feature"
status: "draft"
owner: "Operator / Example"
created: "2026-11-03"
updated: "2026-11-03"
version: "1.1.0"
appetite: "three stages"
features: []
depends_on: ["006-publish-verdict", "008-factory-core", "009-factory-delivery"]
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: submit from dkify, execute with Docker and OpenHands, read back verified evidence

## Outcome

Operator can submit a checked intent through the CLI to the API, follow its progress, and receive a verified result from Docker-backed OpenHands execution. Integrate the factory-core dependency with one bounded prepared stage, first serially and then with two independent tasks, preserving dkify's gates, attempt records, human authority and attributable cost. Reuse the existing OpenHands service outside Kubernetes; Kubernetes hosts the product API and supporting services. Health, conversation completion and model responses alone never prove completed work.

## Users and situation

When Operator has a small, approved repository change, he needs a working CLI/API path and repeatable execution fixture before additional infrastructure. An operator must distinguish authentication, admission, execution, verification, delivery and deployment failures, recover interrupted work, and identify exactly which checkout, image, gate contract and credentials authorized an attempt.

## Current state (verified)

Evidence was collected on 2026-11-03 CT and refreshed at approximately 22:46 CT. Recheck changing state during planning; observations are not deployment guarantees.

- PR #22 merged at 22:25 CT; refreshed `origin/main` is `fec658d135f031416eba146326b06e3ff73d5045`. Queue proof, landed CI and publication completed successfully. Downloaded verdict reports local/current and stage/current passing, naming API digest `sha256:124547c46a7cdce03d5a530513c741e070e8e5c515c298666c6e0ebd952910ab` (Git fetch; Actions `41771626207`, `41773150687`, `41774540119`; downloaded verdict/proof).
- Live API and committed stage overlay still pin `sha256:e3d0f649e501bd43cae5149ca7bb2c871ac185ab3bc23ec951663e22620310ee`: publication succeeded but stage has not followed it. Stage compatibility is a Docker smoke of the stage startup profile with hosted execution unavailable, not live K3s/Argo or agent-execution proof (`kubectl -n dk-stage get deployment os-api`; `k8s/overlays/stage/kustomization.yaml`; `tools/scripts/image-smoke.sh`).
- Stage readiness returned `200`, `disabled: ["runner_unreachable"]`: hosted execution is intentionally unavailable. Migrations 0001–0010 completed. Runtime/migrator roles are non-superuser without RLS bypass; tenant tables have ENABLE/FORCE RLS (HTTPS readiness; migration logs; read-only database catalog queries; `apps/os-api/src/health/readiness.ts`).
- New `hub-k3s` is one Ready node, eight CPUs, 32 GiB RAM, no pressure conditions. Argo has zero Applications and an unrestricted default project. Stage lacks NetworkPolicies, quotas and Pod Security enforcement labels; Postgres uses 10 GiB node-local storage without an in-cluster backup job (`ssh -J compute-node dk@198.51.100.15`, read-only Kubernetes inventory).
- Working edge backend is `192.0.2.15`; the committed endpoint uses `198.51.100.15`, which failed the same probe. Kubernetes management TLS fails because the management address is absent from its SANs (`infra/edge/hub-stage.yaml:47`; HTTP probes; certificate inspection).
- LiteLLM is healthy at LAN HTTP `198.51.100.14:4000`, including from the API pod. Workload configuration omits gateway/GitHub App credentials. Admission selects the old DeepSeek route; gateway policy requires `dk-fast|dk-mid|dk-premium|dk-judge` (`infra/compute-node/`; `k8s/base/os-api.yaml`; `apps/os-api/src/runs/admission.service.ts`).
- `connect` exits 2 without the ops extension; `intent submit` commits locally. Factory commands, stations and Docker execution are stubs. Old runtime pins standalone dkify 3.10.1 at `6120f1e` and OpenHands SDK/server/tools 1.56.0, unlike hub dkify 3.20.1 (`packages/py/dkify/src/dkify/{connect,intent}.py`; `apps/factory/`; `apps/dkos-runner/runtime/Dockerfile`).
- Existing OpenHands at `https://runner.example.invalid` returned 200 for health and an authenticated read-only conversation-count request. OpenAPI reports Enterprise 1.85.0, V1 app-conversations and sandbox routes. SSH `runner-lan` reaches `runner-host`; its Tailscale IP matches endpoint peer `198.51.100.124`. Four Docker workers used mutable `dk-runner:latest`; sampled worker had 8 GiB RAM and no CPU quota (HTTPS/OpenAPI, Tailscale and Docker inspection; no conversation created).
- Refresh still finds Enterprise 1.85.0 and four workers. Running app image labels cite source `353d0967`; host checkout is `e937ade3`, so checkout and running provenance differ. Upstream SDK/tools/Agent Server/workspace at v1.56.0 use MIT; Enterprise 1.85.0 publishes PolyForm Free Trial terms. Existing commercial rights were not inspected (read-only Docker/Git inspection; [SDK licence](https://github.com/OpenHands/software-agent-sdk/blob/v1.56.0/LICENSE); [Enterprise licence](https://github.com/OpenHands/enterprise/blob/1.85.0/LICENSE)).
- Publisher pending classification fails with unrelated successful historical queue runs. Earlier failed publishes subsequently had real proof failures. Replay-only merge protection is intentional; proof gates publication (`tools/scripts/publish-subject.mjs:472`; Actions `41733854539`, `41716537440`; `.dk/memory/decisions.md`, D-20261103-queue-gates-on-replay-verdict-gates-on-proof).
- Alchemy lacks a `dk` tenant. The `dk-os` repository still exists, but its registry row uses old hub contracts. Updater variable is absent at repository scope; organization scope was inaccessible. Workflow covers stage and production (`data-kinetic/dk-alchemy-v3`, `registry/tenants.yaml`, `.github/workflows/platform.yml`).
- Focused review checks passed 157 tests. Full Docker qualification, real stage onboarding, external execution, per-attempt model configuration and factory-to-Tailscale reachability remain unproven. G1 seeds onboarding records directly (`tests/e2e/g1-fixture.spec.ts`; connector/factory, API policy and publisher/receipt test results).

## Workstreams

### W1. Prove API access and expose infrastructure prerequisites (P1)

- **Problem:** Manual cluster state and incomplete access wiring make healthy HTTP insufficient for connected work.
- **Do:** Add the authenticated organization/project/repository smoke through the existing API and GitHub App. Record infrastructure fixes as owned dependency gates: correct edge/SAN, scoped Argo Application/project, reconciled secrets, backup/restore and namespace isolation/resources. Probe actual API/factory/OpenHands/LiteLLM routes, callbacks and artifacts; specify required auth, GitHub, DNS and database traffic for the infrastructure owner.
- **Don't:** Implement alchemy's repairs in a hub stage, move execution into the API node, or wait for production graduation before API testing.
- **Done when:** The API smoke test passes authenticated readback and credential/tenant refusals. Dependency evidence includes `kubectl -n argocd get application os-api-stage`, TLS probes, network controls and disposable restore, or a named hold. Read-only API smoke may proceed while durability/promotion remains held; persistent execution may not bypass its required gates.
- **Risk:** High: authentication, network isolation, secrets and durability span repositories.

### W2. Reuse Docker/OpenHands through one adapter (P1)

- **Problem:** Enterprise app API is not the old SDK's localhost Agent Server; mutable workers do not prove compatibility.
- **Do:** Qualify Runner-host first and select a supported deployed interface; bind conversations/sandboxes to factory attempt IDs. Reuse OpenHands SDK/tools, conversation/events and workspace/Agent Server components through the existing adapter contract. Prove checkout upload, command execution, artifacts, exit classification and teardown. A reproducible gap may use documented extensions, then a narrow maintained fork of the compatible execution component. CI publishes the pinned runtime with provenance/SBOM, actual hub dkify bytes and a tested component set; consumers use digest/read-only registry access. Each attempt uses an expiring, budgeted LiteLLM lane key and measured spend.
- **Don't:** Assume the root app URL is an Agent Server, Enterprise/SDK version numbers match, or shared settings can be changed. OpenHands must not schedule stages or publish GitHub changes.
- **Done when:** `test_openhands_pinned_fixture` verifies the pinned no-model case, then an approved model task. A fork has a failing upstream reproduction and passing patched control, retained upstream tests, licence inventory and provenance. Missing capabilities, incompatible API/gateway and failed cleanup refuse by name. Record app, guest, OpenAPI and runtime identities separately.
- **Risk:** High: per-attempt model overrides, artifact access and scoped lifecycle need proof against the existing service.

### W3. Connect the CLI to durable factory intake (P1)

- **Problem:** Authenticated submission and durable stage admission are missing.
- **Do:** Implement `dkify.extensions:ops` connection, authentication, submission, status/events, cancellation and evidence retrieval. Define the versioned intent-to-admission translation; the API currently expects requirements/planning sets. Align admission routes to lane aliases; retain caps and admit two simultaneous tasks only for stage C's bounded proof. Bind to factory-core's validated idempotent intake and durable claims/leases. Reuse authorization, RLS, scoped grants and events; map product run readback to stage state with one writer per entity. Missing core capability is work for 008, not a duplicate here.
- **Don't:** Add agents, stored runtime credentials or an HTTP service to standalone dkify. Preserve offline submission/local planning; do not copy scheduling into OpenHands or add a queue service.
- **Done when:** `test_connected_submit_idempotency` submits twice and reads one admitted run. Two workers cannot claim one stage; restart/expired-lease cases reconcile without duplicates. Readback remains tenant-scoped/redacted; invalid intents, stale refs and unauthorized repositories fail before execution.
- **Risk:** High: admission translation and concurrent retry semantics cross CLI/API/database boundaries.

### W4. Complete one stage, then two independent tasks (P1)

- **Problem:** Agent completion does not prove verified, integrated or deliverable work.
- **Do:** Integrate the execute adapter with 008's stations and scheduling. Validate/adopt the prepared plan through dkify, then exercise a serial fixture and graph-independent tasks in separate Docker workspaces with overlapping execution. Verify trusted gates, merge waves in order and run integrated gates. Stage C consumes 009's accepted read-only judge on the verified head; it adds no judge station. Return artifacts/cost/checkpoints through the API; leave delivery primitives and adoption to their reserved owners.
- **Don't:** Reimplement stations/wave scheduling, extend the retiring Runner, synthesize attempts or auto-resolve conflicts. Guests cannot tick/publish/approve; an unimplemented station returns unavailable, never placeholder success.
- **Done when:** `test_factory_stage_fixture` proves serial/concurrent execution, real attempts and independently verified integrated readback. Timeout, cancel, duplicate callbacks, lost responses and restart preserve verified checkpoints or settle failure. Retry duplicates no admission/tick/result; teardown leaves other workloads untouched. Real draft publication remains 009's separate qualification.
- **Risk:** High: verification, integration and recovery can otherwise produce false green or duplicate writes.

### W5. Join evidence to stage delivery and reconcile findings (P2)

- **Problem:** Manual pins, absent enrollment and historical contradictions prevent reproducible promotion.
- **Do:** Maintain an evidence/dependency matrix: 006/feature 007 supplies subject-linked pending repair and historical-success/current-pending coverage; reserved 007 alchemy work supplies enrollment and stage-only updates. Consume their accepted reader/digest evidence and keep API/runtime images distinct. Reconcile plan/parked references, environment naming, credentials and assessment claims. Write procedures and owned secondary-finding dispositions.
- **Don't:** Change accepted merge method/policy, globally enable the stage/production updater matrix, or require production graduation before API smoke.
- **Done when:** `./.venv/bin/dkify app check` passes and the execution evidence joins intent/stage/task/attempt/tree/checkset/sandbox/cost. Link publisher regression proof and stage Healthy/Synced evidence when supplied; otherwise record explicit deployment holds. First connected execution is not reported as automatic promotion. Every missing prerequisite names owner and release condition.
- **Risk:** High: cross-repository promotion and privileges require exact subject linkage.

## Constraints

- Three hub stages/PRs: **A** CLI/API access and interface discovery; **B** pinned remote task and verified return; **C** two-task concurrency/recovery and evidence. Stage A can use isolated fixtures. B/C require accepted 008 tool-safety/intake/lease/execute capabilities and actual shared database/network access. C additionally requires 008's ordered integration/checkpoints and 009's accepted judge capability. Frontmatter names reserved dependencies, not completed work. Stop a stage with missing prerequisites and advance its owner separately.
- 007-alchemy-promotes-staging owns infrastructure PRs; 006/feature 007 owns publisher repair; 009-factory-delivery owns judging/delivery/close; 010 owns retirement. Their work is outside 018's three-PR budget, explicitly tracked, and cannot be concealed inside its stages. Missing infrastructure needed for safe persistent execution blocks B; promotion-only work does not block A. Split 018 before code if its own adapter/connector/fixtures exceed the appetite.
- Follow `common/spec/technical-specification.md` and `.dk/memory/principles.md`: dkify verifies; factory schedules; runner executes one task; os-api owns product authority. Plugins adapt outside systems; harnesses own their line of work. Preserve append-only evidence, forced RLS, idempotency and validated contracts.
- Use workspace dkify 3.20.1 and runtime pins naming actual hub bytes. Preserve offline evidence parity. Prove candidate-tree commit/rollback safety from factory-core prerequisites before unattended work. Green is configured gates, including `dkify check`; local/CI evidence must agree.
- Doppler project `dk` is the secret source of truth through alchemy's supported reconciliation. Canonical names: `OH_API_KEY`, `OH_API_URL=https://runner.example.invalid`, without trailing whitespace. Secret values never enter Git, fixtures, manifests or logs. OpenHands control credentials, Docker access and GitHub write authority stay trusted; guests receive only approved scoped grants. Use a dedicated service credential before persistent deployment; rotation remains an owner action.
- All model calls use Compute-node LiteLLM lane aliases, with scoped expiry/budget and no provider-key fallback. Prove TLS/Tailscale access from actual callers and guests. Retain USD 1/run and USD 20 aggregate qualification ceilings; test expiry/budget denial. Begin concurrency at one; qualify two in stage C with CPU/memory/deadline limits. Cite applicable recorded paid-run authorization; a scope or budget increase needs a new owner decision.
- Validate the platform `stage` to runtime `staging` mapping instead of broadly renaming environments. Retain runtime-pin requirements under the unavailable profile; do not weaken readiness/policy to bypass missing configuration.
- A narrow execution-component fork is authorized for a demonstrated gap, within this appetite. Preserve upstream history/notices, source SHA, licence, retained tests, patch differences and maintenance owner through `common/adoption.md` and `tools/adoption/records/`; run the existing checker. Keep one authoring source and an upstream-update/patch-retirement procedure. Scan the actual Linux runtime dependency closure; the hub lockfile alone does not cover it. Scope expansion requires splitting, not weakening gates.

## Out of scope

- E2B, Kubernetes-native sandboxes, additional agent backends, another Enterprise application stack and infrastructure consolidation. The dedicated Docker execution fallback and a narrowly justified compatible execution-component fork are allowed.
- Production activation/graduation, paid capacity purchases, unrelated application repair, catalog/public split or desktop work. Full factory-core, draft delivery, publisher repair and alchemy implementation remain separately owned dependencies.
- Runner retirement before three green factory stages; full autonomous planning as prerequisite for a prepared-fixture execution.

## Known answers

- **Chosen now:** Docker/OpenHands, reusing Runner-host over Tailscale first. This supersedes E2B-first selection for this intent. If scoped model authority, pinned inputs or teardown are unsupported, use a dedicated digest-pinned Docker/OpenHands worker through the same adapter on approved existing capacity; report incompatibility before changing shared configuration.
- **Reuse/fork decision:** Prefer a pinned upstream execution component, then a small tested patch/fork. Select by the acceptance fixture, not latest release. Reuse agent/tools/events/workspaces while DK keeps tenant authority, scheduling, verification and delivery. Do not fork Enterprise UI/billing/automation to obtain an execution capability. Published Enterprise trial terms restrict distribution and use beyond 30 days/year without a commercial licence; verify applicable existing rights before durable reliance. A compatible MIT execution runtime is the fallback; Enterprise service reuse is an optimization, not a permanent product dependency.
- **Single authority:** OpenHands supplies agent/workspace execution; factory stations and dkify verification remain authoritative. Reuse approved API security/delivery primitives; do not revive the dropped server-based control design.
- **Interface evidence:** Use the deployed [OpenAPI](https://runner.example.invalid/openapi.json) as the versioned discovery source. The [app API](https://docs.openhands.dev/openhands/usage/cloud/cloud-api) and [Agent Server](https://docs.openhands.dev/sdk/guides/agent-server/overview) are separate interfaces. Probe the actual authentication scheme instead of copying an SDK example into the app client.
- **Persistence:** Follow shared-Postgres tenant `dk` policy for factory records. Existing API database owns product records; map identities explicitly. Add no Docker database/broker. Temporary node-local API tests do not establish durable factory readiness.
- **Merge:** Preserve D-20261103-queue-gates-on-replay-verdict-gates-on-proof and MERGE linkage. The earlier review's proposed mandatory runtime-proof merge check is withdrawn; fix publication classification without changing the owner's policy.
- **Ownership:** Intent 006/feature 007 owns publisher repair; reserved alchemy work owns enrollment; 017 owns CI performance. Its number is occupied: CLI allocated this brief as 018. Reconcile stale E2B/017 references during planning.
- **Secondary findings:** Assign owners/evidence in `common/` for stale DNS, Compute-node registry membership, separate LAN segments, unreachable Worker-node SSH, old-cluster OutOfSync applications and backup/drill failures. Route `test_closed_stdout.py`/`hook_slow` timing investigation to CI ownership while preserving pipe semantics; do not assume threshold widening. Record the reported exposed GitHub PAT for owner rotation. Each disposition states whether this fixture depends on it.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Confirm authorization covers paid qualification and repository publication | Operator | Reuse applicable recorded approvals; default target is approved `data-kinetic/dk-test-repo`; ask only for new scope |
| Approve shared-service changes, credential rotation, merges and infrastructure rollout | Operator | Against concrete reviewed configuration and evidence |
| Raise budgets/capacity, enable production or change execution substrate | Operator | Separate explicit decision; none follows from this document |

## Verification

Use disposable fixtures and temporary `DKIFY_HOME`; fake providers cover refusal controls before approved live runs. The named `test_*` cases above are acceptance targets to implement, not existing proof. Pair negative tests with passing controls at the same version. Capture redacted commands, native run IDs and artifacts under feature verification; procedures belong in `common/runbooks/`.

| Proof | Required evidence |
|---|---|
| Access | Valid API readback, tenant refusal, GitHub onboarding, actual caller-to-OpenHands and guest-to-LiteLLM TLS paths |
| One task | Pinned checkout/image/tool versions, CLI admission, trusted gates, real attempt, artifacts, metered cost |
| Two tasks | Graph independence, workspace/key isolation, overlapping execution, bounded resources, ordered merge, integrated gates/judge |
| Recovery | Timeout/cancel cleanup, key revocation, restart reconciliation, late callback deduplication, no duplicate admission/tick/result |
| Authority | No control/provider/write credentials in guest/files/logs; no host Docker socket or writable host checkout; expired/over-budget key and unapproved-delivery refusal |
| Upstream/fork | Exact upstream/app/guest identities, supported interface/OpenAPI digest, adoption/licence inventory, retained tests and gap reproduction; same security/lifecycle fixture passes without Enterprise-only dependencies |
| Dependencies | Accepted 008 safety/claim/integration evidence; infrastructure restore/isolation/access; publisher and stage-promotion evidence or explicit separate holds; held production |

`./.venv/bin/dkify intent check 018` must pass before `$dk-auto`. Declare files/gates, then graph/analyze/stage checks before implementation. Run Docker suites serially. Compare local/factory stage state, commits and attempt records offline, normalizing only run IDs/timing. Report code-ready, landed and runtime-observed separately; external holds name owner and release signal.

## Open questions

1. Does deployed Enterprise 1.85.0 expose every per-attempt control? Default: prove its V1 contract first; select one interface and use the same thin Docker fallback if required capabilities are missing. Read-only access is proven; execution is not.
2. Which deployed component reaches private OpenHands and shared Postgres? Default: trusted factory worker on approved DK capacity with Tailscale; prove routes before scheduling without public exposure.
3. Can Runner-host workers be configured without disrupting shared sessions? Default: task-specific workspaces/credentials only; use dedicated existing Docker capacity if ownership or cleanup cannot be proven.
