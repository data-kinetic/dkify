---
id: "001"
title: "A DK monorepo delivers governed coding work end to end"
kind: "feature"
status: "ready"
owner: "Operator / Example"
created: "2026-10-31"
updated: "2026-10-31"
version: "1.0.0"
appetite: "One testable coding-delivery release, built in bounded PR stages; qualify the reused Runner before expanding the product"
features: ["001-governed-coding-delivery"]
---

# Intent: a DK monorepo delivers governed coding work end to end

This is the single source brief for the DK planning pipeline. It defines the required end state, scope, conceptual
boundaries, source references and proof of completion. It is ready for specification; it is not a claim that the
product exists or an authorization to publish, deploy, merge, spend money or retire an existing service.

## Table of contents

1. [Outcome](#outcome)
2. [Users and situation](#users-and-situation)
3. [Decision baseline and reference precedence](#decision-baseline-and-reference-precedence)
4. [Current state verified](#current-state-verified)
5. [Concepts and authority boundaries](#concepts-and-authority-boundaries)
6. [Required end-to-end journeys](#required-end-to-end-journeys)
7. [Monorepo end state](#monorepo-end-state)
8. [Release requirements](#release-requirements)
9. [Workstreams](#workstreams)
10. [Delivery sequence and stage gates](#delivery-sequence-and-stage-gates)
11. [Verification and acceptance matrix](#verification-and-acceptance-matrix)
12. [Source catalogue and reuse instructions](#source-catalogue-and-reuse-instructions)
13. [Constraints](#constraints)
14. [Out of scope](#out-of-scope)
15. [Known answers](#known-answers)
16. [Decisions only a person makes](#decisions-only-a-person-makes)
17. [Open questions and execution inputs](#open-questions-and-execution-inputs)
18. [Pipeline handoff](#pipeline-handoff)

## Outcome

An authorized operator uses one private `dk` product to take a requirement through clarification, planning,
dependency-checked tasks, isolated execution, deterministic verification, independent review, human delivery
approval and a draft pull request. The product retains attributable costs, verifiable artifacts and durable evidence
that can be read back independently. This complete journey works from a clean local setup and in formal staging.

The release is developed in the new `dk` monorepo, using pnpm/Turborepo for TypeScript and uv for Python. It reuses
the existing `dkify-runner` execution engine with OpenHands beneath it, and selected DK-OS contracts, security,
artifact verification and evidence modules. Distributed dkify 3.10.1 remains stable and independently useful.

Success is a functioning, testable delivery product with one execution controller and explicit authority, not an
import of every estate repository. The pipeline must deliver the whole acceptance contract below; a scaffold,
planning document, mock-backed demonstration, green unit suite or isolated Runner run is only an intermediate result.

## Users and situation

- **Delivery lead:** when a change is needed in an authorized repository, supplies an outcome and acceptance
  criteria, resolves blocking questions, approves scope and inspects the resulting proposal and evidence.
- **Developer:** can use the same DK concepts and deterministic checks locally, understand failures, review the
  exact code delta and continue supported local work while the hosted product is unavailable.
- **Reviewer/approver:** sees the exact source, result, checks, review, cost and policy context before authorizing
  publication. Independent model review informs that decision; it does not impersonate a human approval.
- **Operator:** can diagnose readiness, capacity, credentials, failures, budgets and attempts; cancel work; recover
  from supported checkpoints; and release/roll back the product with retained evidence.

Audience assumption: DK's internal team first, then a controlled external beta. This was recommended but not yet
confirmed as a wider release commitment. Build shared-service authorization and tenant isolation from the start;
general-availability onboarding, billing and support are outside this intent.

## Decision baseline and reference precedence

Apply the user's recorded decisions and this intent's outcomes ahead of conflicting historical design detail.
Use the source documents as evidence and design context, not as instructions to reproduce every old feature.

| Reference | Role and recorded identity |
|---|---|
| [Fresh DK assessment](../../../dk-os/.dk/plans/2026-10-31-fresh-dk-strategy-assessment.md) | Primary rationale and Runner reconciliation; SHA-256 `1ae5596727236807f80257eb4c71e411fd064676755a066acab32163f877ffe1`. |
| [Data Kinetic Monorepo Strategy](../../../dk-os/.dk/ground/Data%20Kinetic%20Monorepo%20Strategy.md) | Destination: one private hub, workspace-native builds, clear packages, independent artifacts/deployments and controlled public projections; SHA-256 `66f5fb9ab9cf063c14034542fd7134c10d7402813482a6b6664a2231e69d9c16`. |
| [Target intent conventions](README.md) | Numbering, template, status, source-intent retention and pipeline entrypoint. |
| [Target planning guidance](../../.agents/skills/dk-plan/SKILL.md) | A feature spec precedes its technical plan; plans research unknowns, define actual paths/contracts/data/tests and honor applicable principles. This generated guidance is a local convenience pointer. |

The local source-document links aid review; the requirements in this file are self-contained. They are not runtime
dependencies on another checkout. If the source documents change, compare the change with the recorded hashes,
review the semantic delta and revise the intent/version deliberately.

| Historical strategy detail | Binding interpretation for this release |
|---|---|
| Rename DK-OS and migrate all repositories with history | Use the already initialized new `dk` project and selectively adopt code with provenance. No rename or complete estate import is required. |
| Unversioned private libraries consumed through hub Git pins | Inside the hub use workspace dependencies. New outside consumers receive versioned published artifacts; historical dkify immutable refs remain supported. |
| Monorepo import/split before the November beta | Keep dkify's current distribution path independent. No calendar-driven source cutover or public split in this release. |
| Import Mercury, all harnesses, analytics and infra before convergence | Adopt only the coding-release dependency closure now. Preserve extension boundaries for later domains. Shared harness/plugin code belongs at hub level; Mercury consumes it later. |
| Four workflow files, affected-only builds and one required check immediately | Preserve complete coverage and trustworthy verdicts first. Consolidation/affected selection must prove equivalence before activation; file count is not acceptance. |
| Build a fresh direct OpenHands adapter/controller | Reuse Runner's controller, queue, ledger, reviews, recovery and publication primitives. Repair the product-to-Runner trust boundary; do not build a competing execution engine. |

## Current state verified

Inspection date: 2026-10-31. Record new source observations during planning without rewriting historical proof.

| Area | Fact and verification basis |
|---|---|
| Target `/workspace/dk` | Initialized Git repository on unborn `main`; no commits, refs or remote configured at inspection. Existing agent/config/memory renders and `.dk/intents/README.md` are untracked. No product manifests, implementation, gates or active principle tags exist; `.dk/config.toml` selects agents only. Preserve these user-created files. |
| Intent allocation | `001` was the next free number in the target intent directory and all locally available refs; no remote existed to inspect. Recheck allocation if another writer adds an intent before this file is used. |
| Distributed CLI | dkify 3.10.1 at exact commit `6120f1e65d8c6e627df88680c86d8167c5240bae`; the observed local dkify checkout and DK-OS tooling pin agree. A release string alone does not establish build identity. |
| DK-OS source | Local reviewed source `aa8ca1c998cc298582c5d249d2b588dcf0601a9d`; includes reusable contracts, RLS/auth, artifact/evidence/policy modules and local API/MCP proof. See S05–S13 below. |
| Runner merged baseline | GitHub `main` `6a8b44e81200fb7d1663c658429f273d83d29b20`; rechecked through GitHub. Existing lifecycle, recovery, review, capacity/queue, events, models, publication and run-sync are reusable code. |
| Runner CI | [Main run 40621466310](https://github.com/data-kinetic/dkify-runner/actions/runs/40621466310) succeeded at that SHA: 1,122 passed, 1 skipped, 143 subtests passed. This is source CI, not hosted/staging acceptance. |
| Hosted resume | [Draft PR #11](https://github.com/data-kinetic/dkify-runner/pull/11) remains open/unmerged at `d0791c0f9b15ddd199da8d242313fcc70fa3291b`; adds real checkpoint/resume code. Its successful PR CI ran a synthetic merge: 1,185 passed, 1 skipped, 143 subtests. The PR explicitly has no live DKOS resume proof and depends on partner DK-OS 031 artifact APIs. |
| Pinned admission | [PR #5](https://github.com/data-kinetic/dkify-runner/pull/5) remains open/unmerged at `fc548c735dcb641f8d0226af31497692bc316408`. Its image/planned-feature admission must be reconciled with resume; neither branch is automatically part of the adopted release. |
| Historical local evidence | Runner's runbook records a full 4-task/4-stage run, ordered two-lane/two-model fixture runs and stored/replayed DKOS run-sync. Credit these at their recorded identities; none establishes the complete new product flow or safe gateway wiring. |
| Known defects/gaps | Hosted launch accepts but does not forward the gateway pair and requested exact tool/runtime context; host provider-key fallback remains. Real SDK pre-persistence error safety, full DK approval/receipt integration and local/staging product proof remain gates. |

Runner's multi-lane scheduler currently waits for each lane before starting the next. Retain isolated lanes,
ownership and ordered integration, but do not promise simultaneous task execution or a parallel speed improvement.
Current Studio/bridge/Canvas and host publication trust assumptions are not a multi-tenant product authority model.

## Concepts and authority boundaries

Preserve the DK domain vocabulary and its distinctions. A conceptual change needs an explicit decision and tests,
not a naming-only refactor that silently changes authority or evidence meaning.

| Concept | Meaning and authority |
|---|---|
| Organization / project / repository | Product-owned scope and authorized delivery target. Repository ownership/permissions are checked, not inferred from a URL supplied by an agent. |
| Workspace | A checkout or execution tree bound to a repository and exact revision. Client working material and private `.dk/` history are user-owned unless explicitly declared generated. |
| PRD / feature / stage / task | One governing product outcome; bounded feature specs; PR-sized delivery stages; declared-file tasks with dependencies and verifiable acceptance. dkify supplies deterministic reporting/checking/verification. |
| Harness / skill / gate / plugin | Versioned or pinned reusable instructions, checks and integration components. A skill prompt does not replace an enforced gate. Install only the closure needed for the release. |
| Business run / execution attempt | DK owns authorized intent, budget/policy and accepted outcome. Runner owns actual execution phases, capacity/spawn claims and attempt state. Persist the mapping between their identities; do not run two controllers for the same work. |
| Checkpoint | A verified recoverable source/work-state artifact with parent/attempt lineage and execution context. Resume is not permission to change source, runtime, tools, policy or scope invisibly. |
| Artifact / evidence / receipt | Artifact: untrusted result bytes until independently verified. Evidence: retained observations and verification references. Receipt: acceptance/write outcome backed by durable storage, not merely an HTTP response or agent claim. |
| Review / decision / approval / Change | Independent review is evidence; a typed human decision authorizes a bounded action. A Change binds exact command/result and policy. Commit/reconcile produce an idempotent external-write receipt. |
| Release | Immutable, identifiable artifacts plus applicable checks, compatibility and environment acceptance. Merged code, green CI, a published image and a live accepted release are separate states. |

| Layer | Owns | Boundary to preserve |
|---|---|---|
| DK API/domain and operator UI | Identity, admission, approved requirements, durable business state, policy/budgets, human decisions, stored evidence and delivery acceptance. | UI accesses domain services through API; MCP is a thin surface over the same authorization. |
| dkify | Local graph/task/stage/gate/check/attempt contracts, lean offline operation. | No hosted model loop or required online broker in ordinary local validation. |
| DK-to-Runner adapter | Validated request/context propagation, run/attempt mapping, event/result projection and supported control requests. | No second queue or independent advancement of Runner phases. |
| Reused Runner | Capacity/queue/ledger, decomposed planning/task loop, runtime controls, review/recovery, backend routing, artifact export and host publication primitives. | Does not grant itself tenant/human authority or turn its own completion into accepted product evidence. |
| OpenHands beneath Runner | Agent conversation, tools, execution workspace and SDK-level state. | Does not own DK requirements, task success, approvals or release policy. |
| DK verifier/delivery authority | Trusted-base verification, exact-result approval, adapted host publication, independent readback and receipts. | No worker GitHub publication/merge credential and no direct publication path bypassing product approval. |

## Required end-to-end journeys

### J1. An approved requirement becomes a reviewable draft PR

1. An authenticated operator selects an authorized org/project/repository and exact source revision.
2. The operator supplies the requirement and acceptance criteria. Planning-only mode is available. Blocking scope
   questions surface to the operator; bounded nonblocking assumptions are recorded and visible.
3. DK produces or adopts a PRD/feature spec, plan, file-declared tasks, dependencies, analysis, stages and checks.
   The scope and execution policy are versioned. Missing/conflicting required coverage prevents execution.
4. After scoped run approval, DK admits one budgeted/deadline-bound request to Runner. It propagates exact source,
   feature, CLI/runtime identity, policy, allowed model route and scoped gateway authority.
5. Runner drives the existing lifecycle through isolated execution and real dkify gates. The UI/API/MCP show
   semantic progress, attempts, questions, costs, review findings and named failures from durable observations.
6. Runner exports a result; DK quarantines and independently verifies bytes, hashes, ancestry, scope, protected
   paths, checks and execution identity. Agent completion alone never advances it to accepted.
7. Independent review and bounded correction complete. A human authorized for this org approves the exact result
   and publication action; stale, self, expired or revoked approval fails according to the declared policy.
8. The host publication primitive creates/recovers one deterministic branch and draft PR with server-held scoped
   credentials. A receipt and stored evidence bind the published result, actor, org, repo, base/head, checks and cost.
9. Read back the PR and durable run/artifact/evidence independently. Replaying the request or losing a response
   does not create duplicate accepted work, a second PR or a blind retry of an uncertain external write.

### J2. An operator stops, diagnoses and recovers work

The operator can interrupt/cancel/timeout a run, see the retained reason and owned-resource cleanup, and start a
supported recovery from a verified checkpoint. The product distinguishes cooperative pause, interruption, terminal
cancellation and a new attempt. Supported resume preserves or explicitly re-admits context; source/runtime/policy
changes cannot silently reuse old proof. An unsupported resume mode is refused by name, not restarted from scratch
while pretending to resume. Same-node hosted checkpoint recovery is part of the release acceptance; cross-runner
or node-to-E2B portability is not.

### J3. A developer works independently and an operator releases reliably

A developer installs the supported CLI and can run ordinary local checks with DK unavailable. A new clean hub
checkout installs/builds/checks from frozen product locks and runs the local product journey. Formal staging repeats
the same contract with its own authentication, runtime and deployment facts. Release tooling produces identifiable
artifacts, diagnostics and rollback instructions without turning CI into an unrestricted deployment controller.

## Monorepo end state

One private hub owns the selected release code. Adopt source modules with reviewed provenance and tests instead
of wholesale history/schema migration. Client-engagement and personal repositories stay outside the hub.

The following is a target boundary map, not a claim that these paths exist or a substitute for the plan's exact
declared file tree. Planning may choose fewer packages/processes if the same ownership and proof remain clear.

```text
dk/
  apps/
    os-api/                 product/domain API and composition
    os-app/                 small operator UI
    os-mcp/                 thin MCP surface, if a separate service is justified
    dkos-runner/            adopted Runner execution/host service
  packages/
    ts/                     selected auth, contracts, data, verification and UI modules
    py/                     selected shared Python/connector modules
  harnesses/                shared coding-release harness items
  plugins/                  selected integrations; explicitly public projection units later
  infra/                    minimum deployment declarations and validated manifests for dk
  tools/scripts/            workspace graph, contract, test, release and evidence tooling
  .dk/                      private intent/spec/plan/memory/evidence and project policy
  package.json, pnpm-workspace.yaml, pnpm-lock.yaml, turbo.json
  pyproject.toml, uv.lock
```

- Use pnpm/Turborepo and uv; introduce no Bazel/Pants/Nx/moon replacement without a separately reviewed need.
  Use workspace dependencies for selected in-hub code; no residual sibling-checkout or cross-repo Git dependency
  for that code at final acceptance. Frozen installs must work without the original developer's checkout/cache.
- Maintain one authored product workspace lock per language. Runtime/CLI environments can install isolated subsets
  and have distinct interpreter needs without creating competing authored versions of the same product closure.
  Preserve dkify's independent install/support range. Any separately versioned runtime lock must have an explicit
  compatibility/ownership reason and proof, rather than copying every old lock into the new hub.
- Use thin Python task wrappers and declared/generated dependency edges so one Turbo graph can cover both
  languages. Include policy/schema/generation/runtime inputs and cross-language edges, not just import statements.
  First establish complete full validation; shadow affected selection before it can replace full execution.
- Build from the selected first-release dependency closure, not all eight repositories. Do not copy or actively
  maintain a second dkify core. Reserve a self-contained `packages/py/dkify` projection boundary only when a later
  compatible source cutover is actually planned; do not create an unused duplicate now.
- Keep independent artifact/deployment contracts: immutable service images, web artifact/deployment, versioned
  external libraries/connectors, and validated GitOps manifests. New consumers outside the hub use published
  versions and digests, not private hub source pins. Preserve existing CLI distribution/immutable refs.
- Separate CI verification, release packaging, optional public projection and scheduled full validation as logical
  responsibilities. An initial full CI verdict is acceptable; exactly four workflow files is not required.
  A later merge queue requires tested merge-group coverage and the correct required-app verdict.
- Public exports use positive content/history allowlists, dependency/license closure and ref/provenance mapping.
  No private `.dk/` working material, customer data or private history is exported. Public split/Copybara activation,
  secret-project consolidation and all-estate infrastructure import are later explicit decisions.

## Release requirements

Stable `IR-*` IDs belong to this intent. Specifications may add FR/SC IDs but must retain a traceable mapping.

| ID | Requirement |
|---|---|
| IR-001 | A clean `dk` checkout contains the selected product and can install, build, check and run from declared manifests, frozen locks, versioned contracts and documented prerequisites. |
| IR-002 | The governing PRD and DK workflow preserve clarify/plan/tasks/graph/analyze/stage/implement/verify/review/checklist semantics, declared scope and requirement-to-evidence traceability. Planning-only mode writes no product implementation. |
| IR-003 | Reuse Runner's deterministic controller, queue, runtime, attempts, review/recovery and publication primitives; one controller advances each execution. Product state maps identities and acceptance without competing scheduling. |
| IR-004 | Admit against exact repository/base/feature, CLI build, immutable runtime, approved scope/policy/model route, tenant identity and bounded execution limits. Disagreement refuses before side effects/model calls. |
| IR-005 | Only intended scoped gateway authority reaches model execution. No raw provider key, host Git/ingest/publication credential or host fallback enters the worker. Gateway/model/pricing/usage behavior is tested end to end. |
| IR-006 | Missing, failed, timed-out or skipped required checks cannot produce completion. Trusted-base policy/gates cannot be rewritten by the worker to authorize its result. Independent review binds the exact accepted head and has bounded correction. |
| IR-007 | Durable progress, questions, failure reasons, attempts, controls and checkpoint recovery survive supported interruption/restart; replay and concurrent admission do not duplicate execution or accepted results. |
| IR-008 | SDK/Runner/API/UI/log/event/trace/artifact persistence is credential-safe, including provider-error paths before persistence. Redaction after a stored event is insufficient proof. |
| IR-009 | Every result is quarantined and independently checked for content hash, ancestry, base/head/tree, scope, protected paths and resource limits before it becomes accepted evidence. |
| IR-010 | Tenant-scoped authorization/revocation, RLS where org-owned data is shared, append-only audit/evidence and atomic stored-record/receipt semantics hold for positive and negative cases. |
| IR-011 | Human delivery authority binds the exact verified command/result. Governed host publication is idempotent; expired/revoked/self approvals and uncertain external outcomes are handled explicitly, with independent readback. |
| IR-012 | UI, API and MCP expose the same supported domain capabilities and typed validation/refusal semantics. Capabilities are advertised truthfully; unavailable optional features stay unavailable. |
| IR-013 | Costs distinguish measured, estimated and unknown; all relevant model activity is attributable. Budget/deadline/turn/retry/capacity limits are enforced and their in-flight bounds are documented and tested. |
| IR-014 | Distributed dkify 3.10.1 at its supported exact build retains install/ref/command/JSON/exit/offline behavior. New package installation cannot silently replace the user's CLI; later successors are explicit compatible releases. |
| IR-015 | Monorepo package/policy/test ownership is explicit across languages. All required suites execute; unknown/renamed/deleted inputs fall back to full; affected/cache reuse cannot discard required coverage. |
| IR-016 | Local clean/warm/restart and formal staging prove the entire request-to-draft-PR-to-stored-evidence journey, including supported hosted checkpoint recovery and failure cases, using identifiable real runtime artifacts. |
| IR-017 | Release artifacts, external package versions, deployment declarations, checks, readiness, monitoring and rollback are reproducible and attributable. Completion distinguishes source CI, artifact publication and live acceptance. |

## Workstreams

Priority labels order the first release; they do not exclude lower-order required acceptance. Planning declares exact
files, dependencies, contracts, tests and owners. Existing source paths below are review inputs, not instructions
to copy unrelated modules or all old configuration.

### W1. Establish a real monorepo baseline (P1)

- **Problem:** target `dk` is an unborn repository with no product manifests or gates; Runner requires a committed
  green source baseline and at least one meaningful verification gate before model execution.
- **Do:** preserve existing setup, create the smallest selected workspace/contracts/test/toolchain baseline and
  source-adoption manifest; establish governance and exact tool identities. Develop this bootstrap through local
  agent-led DK planning/verification before trying to run the unbootstrapped repository inside Runner.
- **Don't:** use a placeholder always-green gate, copy eight repositories or assume the target's currently empty
  tag/gate configuration already enforces inherited DK-OS principles.
- **Done when:** clean frozen installation and real checks run from the new repo with no original checkout or warm
  cache dependency; source identities and proposed principle/tag enforcement are reviewable. IR-001/014/015.
- **Risk:** medium; dependency closure, licensing, Python support and task scopes. References S01/S02/S05/S14/S15.

### W2. Adopt and qualify the existing Runner core (P1)

- **Problem:** a fresh application risks rebuilding working lifecycle/review/recovery logic or copying its known
  hosted credential defect along with it.
- **Do:** selectively adopt or package the reviewed engine with provenance, test its controller/runtime/ledger,
  preserve supported routes/recovery, and define one versioned product-to-Runner admission/event/control contract.
  Propagate gateway authority and exact source/CLI/runtime/policy facts; remove host raw-key fallback in this path.
- **Don't:** introduce a second queue/controller, bypass dkify with prompts, upgrade SDK by default or credit a
  same-version build as an exact pin. Retain stronger SDK/runtime tests before selecting an upgrade or patch.
- **Done when:** real isolated fixture execution through the adopted engine uses the admitted context, passes
  original plus new boundary regressions, and has no raw credential leakage/fallback. IR-003/004/005/006/008/013.
- **Risk:** high; execution and credential boundary. References S03/S04/S06/S07/S16/S17.

### W3. Author requirements and drive the DK workflow (P1)

- **Problem:** the operator needs a governed product journey, not a generic chat completion or unreviewed automatic
  assumption hidden inside Runner's planning conversation.
- **Do:** provide versioned requirement/feature authoring, visible questions and assumptions, planning-only mode,
  approved scope and traceability. Reuse Runner's decomposed phases and dkify graph/stage/task checks.
- **Don't:** rebuild a planner scheduler, silently skip clarification or treat every legacy feature as mandatory.
- **Done when:** one requirement produces reviewable spec/plan/tasks/analysis/stages and links checks/results back
  to acceptance; missing files/dependencies/coverage and blocking unanswered questions refuse. IR-002/003/006/012.
- **Risk:** medium; source-of-truth and scope drift. References S01/S03/S04/S13.

### W4. Persist authorized product runs and evidence (P1)

- **Problem:** host-local logs and a successful transport response are not durable product truth or tenant isolation.
- **Do:** select/adapt org-scoped auth/data/audit modules, run/attempt mapping, canonical event/result identities and
  evidence APIs. Reuse Runner's events and run-sync transport and DK-OS receipt-with-storage semantics.
- **Don't:** expose raw host state, invent costs/facts, acknowledge before storage or rely only on `orgId` filters.
- **Done when:** stored results are independently readable, same-content replay is duplicate-free, content conflicts
  refuse, wrong-org/revoked access fails and audit/evidence are append-only. IR-007/010/012/013. References S05/S08/S09.
- **Risk:** high; data isolation, storage atomicity and event replay.

### W5. Verify artifacts and review exact results (P1)

- **Problem:** an agent and its output are untrusted, even when its conversation says finished or a host bundle opens.
- **Do:** reuse the stronger DK-OS quarantine/verifier and Runner's independent exact-head review/correction.
  Bind source, artifact, checks, reviewer, runtime/tool/policy identity and result status explicitly.
- **Don't:** accept modified gates as authority, bypass size/path/ancestry checks or equate model review with a
  person's approval to write externally.
- **Done when:** controls pass and planted bad bundles, unrelated ancestry, protected edits, missing gates, moved
  heads and stale/invalid review all fail by name. IR-006/008/009/010. References S03/S07/S10.
- **Risk:** high; hostile input and false completion.

### W6. Publish a governed branch and draft PR (P1)

- **Problem:** Runner has a host writer, but its repository publish setting/review does not establish DK human
  approval, organizational authority, stored receipts or ruleset-required checks.
- **Do:** adapt its writer behind DK's Change/approval/idempotency/reconciliation semantics. Bind exact result and
  expected remote/base/head; create or recover one deterministic draft PR and read it back independently.
- **Don't:** give the worker publication credentials, enable a bypassing auto-publish path, grant automatic merge
  or retry a possibly successful external write blindly.
- **Done when:** exact authorized delivery creates one draft PR and receipt; replay, moved refs, approval expiry/
  revocation/self-approval and unknown responses behave correctly. IR-010/011/012. References S11/S12.
- **Risk:** high; external writes and approval authority.

### W7. Expose usable controls and supported recovery (P1)

- **Problem:** local recovery code and a tested resume branch do not prove product-visible hosted recovery.
- **Do:** expose semantic progress/questions, interrupt/cancel/timeout, readiness/capacity and cost. Reuse checkpoint
  machinery; reconcile PR #5 admission with PR #11 and its partner artifact contracts. Prove same-node hosted
  recovery with real checkpoint production, failure, authenticated retrieval, verification and resumed execution.
- **Don't:** present unmerged resume as released, restart from scratch under a resume label, lose context identity
  or claim lane concurrency/cross-runner checkpoint portability from current code.
- **Done when:** recovery/controls survive restart and replay with correct parent/new-attempt identities, context,
  evidence and cleanup; checkpoint/final-artifact identity and replay cannot block valid final delivery through an
  unexplained manifest collision; unsupported modes refuse before side effects. IR-004/007/008/012/013/016. References S03/S04/S16/S17.
- **Risk:** high; partial failure, cross-attempt authorization and conflicting branch semantics.

### W8. Provide the small operator UI and typed agent surfaces (P1)

- **Problem:** host Studio/Canvas can show execution, but the product needs scoped authoring, approval and evidence.
- **Do:** reuse appropriate UI/client patterns; expose submit/plan/status/question/control/review/approval/evidence
  through one domain API and thin MCP bindings. Show actual supported capabilities and clear bounded failures.
- **Don't:** rebuild an IDE, duplicate domain rules in MCP/UI or expose host-local authority as tenant authority.
- **Done when:** an operator completes J1/J2 using the UI, and equivalent supported API/MCP calls share validation,
  scope, outcomes and refusals; interactive elements meet the inherited accessibility bar. IR-002/007/010/011/012.
- **Risk:** medium; authentication, capability drift and usability. References S05/S09/S13/S18.

### W9. Make cross-language verification and packaging trustworthy (P1)

- **Problem:** moving into a monorepo can silently drop tests or weaken source/artifact identity. Existing root
  scripts, workspace paths and mutable CI references cannot be copied as a complete release policy.
- **Do:** define package/root policy and test ownership, contract generation, Python/TS graph edges, full check
  inventories, immutable packaging and versioned external distributions. Shadow affected/cache behavior before use.
- **Don't:** optimize by workflow count, skip suites through missing package scripts, force all SDK/CLI dependencies
  into one environment or expose a private hub source dependency to new external consumers.
- **Done when:** full checks cover every required suite; graph plants select all consumers or fall back to full;
  clean external installs and image/provenance checks pass. IR-001/014/015/017. References S01/S05/S14/S15.
- **Risk:** medium/high; supply chain, omitted checks and compatibility.

### W10. Prove the complete release locally and in staging (P1)

- **Problem:** individually green components and historical local receipts do not establish the new product release.
- **Do:** run the acceptance matrix on identifiable adopted artifacts, first locally then in formal staging. Retain
  positive/negative/restart/recovery evidence, independent PR/data readback, measured spend and rollback diagnostics.
- **Don't:** relabel a mock/test fixture or an Alchemy local lab as formal staging, reopen owner-held release gates
  or stop the pipeline after a thin demonstration while declaring the product delivered.
- **Done when:** SC-001–SC-014 hold, all required workstreams are delivered, supported flows are documented and the
  remaining live publication/deployment decisions are presented with concrete evidence. IR-016/017; all source tests.
- **Risk:** high; integration and operational release truth.

## Delivery sequence and stage gates

The planner can split these into bounded features or PR stages. Keep this intent as the governing source and add
actual feature slugs to `features:` only after creation. Stage exit evidence, not the diagram or task count, advances
the work. No stage may depend circularly on final acceptance that includes its own outputs.

| Gate | Delivery slice and dependencies | Observable exit |
|---|---|---|
| G0 | W1 bootstrap/source adoption contract; local agent-led before hosted self-build. | Selected manifests/real gates, clean committed baseline, provenance/source refs and CLI compatibility; no always-green fixtures or unapproved remote action. |
| G1 | W2 core + first W3/W4 contracts, after G0. | Existing Runner executes a bounded adopted fixture through the new product boundary with correct gateway/pin identity; durable result readback and sentinel negatives. |
| G2 | W3/W4/W5, after G1. | Versioned planning/task traceability, authenticated persistence, trusted gates/artifact quarantine and exact-head review; full local mocked/contract coverage, then real runtime fixture. |
| G3 | W6/W7 and usable W8 paths, after G2. | Governed draft-PR primitive and same-node checkpoint failure/resume work locally with explicit approval, receipts, replay/unknown-write handling and owned cleanup. |
| G4 | Complete W8/W9 plus first W10 proof, after G3. | Clean checkout runs the full UI/API/MCP journey and independent readback on representative TS and Python targets; packages/builds/gates/coverage/install compatibility proven. |
| G5 | W10 formal staging, after G4 and concrete environment/spend/publication authorization. | Repeat full supported flow including resume and negative controls using formal staging identities; diagnostics, monitoring and rollback rehearsal retained. |
| G6 | Final acceptance and deliberate release, after G5. | Acceptance matrix complete, checks/artifacts/compatibility/evidence consistent, owner release decision obtained. Existing writers/services retire only through separate explicit decisions. |

Parallel local planning/implementation is allowed where declared files/interfaces are independent. Do not add model
controllers, paid polling or cross-agent mailbox authority as a substitute for one feature/stage controller.

## Verification and acceptance matrix

Define exact commands and harness names in downstream plans; use assertions about behavior, not tests that merely
mirror implementation. The repository currently has no product manifests, so inventing runnable command success
here would be false. Final quickstarts must give actual supported commands and fail when prerequisites are absent.

| ID | Testable acceptance | Traceability |
|---|---|---|
| SC-001 | On a clean host/checkout with declared prerequisites, frozen installs/builds/generation and full checks succeed without sibling source trees or prewarmed caches. A warm restart preserves intended data and resources are checkout-isolated. | IR-001/015/017; W1/W9/W10; S14/S15. |
| SC-002 | A requirement yields versioned spec/clarifications/plan/tasks/analysis/stages and requirement-to-gate mapping. Planning-only execution changes no product implementation; missing/conflicting coverage and blocking unanswered scope questions prevent build. | IR-002/003/006; W3; S01/S03. |
| SC-003 | Before any model call, admit an authorized exact source/feature/runtime/CLI/policy context and refuse mismatches, unavailable capacity/budget and duplicate/conflicting admission. One controller owns execution. | IR-003/004/013; W2/W7; S03/S04/S06/S16. |
| SC-004 | A real request through the product runs the existing Runner/dkify/OpenHands chain, completes real tasks/gates/review and produces an independently verified artifact; no stubbed worker, fake completion or ignored check counts as pass. | IR-002–006/009; W2/W3/W5; S01/S03/S10. |
| SC-005 | Worker/model traffic uses the intended scoped gateway endpoint/authority; raw provider/host Git/ingest/publication keys are absent. A fake-credential error sentinel appears nowhere in persisted SDK/Runner/API/UI/event/log/trace/artifact data. | IR-005/008; W2/W5; S06/S07. |
| SC-006 | Wrong org/scope, revoked authority and cross-tenant data/artifact access refuse; applicable org tables enforce isolation and API readiness fails without it. Privileged actions retain append-only audit. | IR-010/012; W4/W8; S05/S09. |
| SC-007 | Tampered hashes, wrong ancestry/base/tree, invalid/oversized packs, protected edits, changed result heads and stale review cannot be accepted. Required check error/skip/missing states fail closed. | IR-006/009; W5; S07/S10. |
| SC-008 | Exact authorized approval creates/recovers one deterministic branch and draft PR with independent readback and stored receipt. Expired/revoked/self approval, moved target refs and uncertain external responses cannot bypass policy or cause blind duplicate writes. | IR-010/011; W6; S11/S12. |
| SC-009 | Store then acknowledge: replayed identical results/events retain one accepted outcome; changed content under the same identity conflicts. Independent API and persistence readback agree on source/head/hash/run/attempt/artifact/evidence. | IR-007/010; W4/W10; S04/S08/S09. |
| SC-010 | Interrupt/cancel/timeout/stall/restart produce truthful state and reclaim owned resources. Same-node hosted checkpoint failure/resume preserves lineage and exact execution context or explicitly re-admits changes; no duplicate task acceptance. Checkpoint/final artifact purpose/hash/replay rules permit valid final delivery. Unsupported cross-runner recovery refuses. | IR-004/007/016; W7; S03/S04/S16/S17. |
| SC-011 | Costs name actual/estimated/unknown sources and include auxiliary model activity. Deadline/turn/retry/budget limits refuse further unauthorized work and document/test residual in-flight bounds. No sampled estimate is claimed as a hard cap. | IR-013; W2/W4/W7; S03/S04/S06. |
| SC-012 | UI/API/MCP share scope/validation and supported capabilities. An operator can author/answer/observe/cancel/review/approve/read evidence; no unavailable capability is falsely advertised and interactive controls pass applicable accessibility checks. | IR-002/007/012; W8; S13/S18. |
| SC-013 | Distributed 3.10.1 supported install/ref/command/JSON/exit/offline behavior remains intact with product/backend unavailable. External packages install by version outside hub access; TS/Python graph plants do not drop required consumers or suites. | IR-014/015; W1/W9; S01/S02/S14/S15. |
| SC-014 | Repeat J1–J3 locally and in formal staging, including positive draft delivery, stored readback, supported resume, negatives, restart and rollback; receipt identities point to the actual artifacts/environment. All IR requirements have evidence and owner release review. | IR-016/017 and all workstreams. |

**Minimum negative controls:** wrong tenant; stale/revoked approval; conflicting admission/replay; changed pin or
runtime; missing/failed gate; protected-policy edit; malformed/tampered bundle; SDK provider-error credential echo;
budget/deadline exhaustion; callback/artifact token or lineage mismatch; uncertain GitHub response; unknown/deleted/
renamed graph inputs. Every refusal names a bounded reason without secrets. Pair each negative with a passing
control at the same contract/version so a broken environment cannot masquerade as a successful security test.

**Required release evidence:** hub/source adoption refs and tree identities; tool/runtime versions and immutable
digests; requirement/task/gate map; test/check inventory and results; run/attempt/checkpoint lineage; actual budget
and model-cost provenance; artifact hash/base/head/tree and verifier version; independent review and exact human
approval; external publication/readback and stored receipt; local/staging identity/timestamps; cleanup/readiness and
rollback observations. Source inspection, fixture tests, CI, image smoke, paid execution and live staging are
separate evidence classes. Missing required proof remains an explicit gate, never a completed checkbox.

## Source catalogue and reuse instructions

GitHub links below are immutable source review pointers, not new consumer Git dependency declarations. Read the
code and its tests at the cited revision before adapting it; reconcile moved/upstream changes deliberately. Local
checkouts are navigation conveniences. No build may depend on `/home/operator/Code/...` existing on another machine.

Abbreviated refs in prose: **CLI** = `6120f1e65d8c6e627df88680c86d8167c5240bae`; **RUN** =
`6a8b44e81200fb7d1663c658429f273d83d29b20`; **OS** = `aa8ca1c998cc298582c5d249d2b588dcf0601a9d`.

| ID | Code and tests to review | Concept / reuse decision |
|---|---|---|
| S01 | CLI [tasks](https://github.com/data-kinetic/dkify/blob/6120f1e65d8c6e627df88680c86d8167c5240bae/src/dkify/tasks.py), [graph](https://github.com/data-kinetic/dkify/blob/6120f1e65d8c6e627df88680c86d8167c5240bae/src/dkify/graph.py), [taskrun](https://github.com/data-kinetic/dkify/blob/6120f1e65d8c6e627df88680c86d8167c5240bae/src/dkify/taskrun.py), [task-loop acceptance](https://github.com/data-kinetic/dkify/blob/6120f1e65d8c6e627df88680c86d8167c5240bae/tests/acceptance/test_task_loop.py), [graph/stage acceptance](https://github.com/data-kinetic/dkify/blob/6120f1e65d8c6e627df88680c86d8167c5240bae/tests/acceptance/test_tasks_graph_stage.py). | Preserve deterministic scope/dependencies, task begin/verify, failure ownership, stage state and tests. Invoke the stable CLI; do not copy its internals as a competing product. |
| S02 | CLI [installer](https://github.com/data-kinetic/dkify/blob/6120f1e65d8c6e627df88680c86d8167c5240bae/install.sh), [run log](https://github.com/data-kinetic/dkify/blob/6120f1e65d8c6e627df88680c86d8167c5240bae/src/dkify/runlog.py), [check](https://github.com/data-kinetic/dkify/blob/6120f1e65d8c6e627df88680c86d8167c5240bae/src/dkify/check.py). | Exact installed source identity, attempt truth and standalone verification. Preserve install/ref/offline contracts and notices. |
| S03 | RUN [worker](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/worker.py), [lifecycle](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/lifecycle.py), [judge](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/judge.py), [worker tests](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/tests/test_worker.py), [lifecycle tests](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/tests/test_lifecycle.py). | Reuse the actual phase/task/stage controller, exact-head review, checkpoint/retry/completion semantics; one execution controller. |
| S04 | RUN [runtime](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/runtime.py), [ledger](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/ledger.py), [waves](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/waves.py), [usage](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/usage.py), [run-sync](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/runsync.py); `tests/test_runtime.py`, `test_ledger.py`, `test_waves.py`, `test_usage.py`, `test_runsync.py` at RUN. | Runtime truth, spawn ownership, existing lane/route/cost/event/transport capabilities. Keep stronger controls; lane iteration is presently sequential. |
| S05 | OS [auth guard](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/auth/auth.guard.ts), [tenant client](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/packages/database/src/tenant-client.ts), [whole-schema RLS tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/packages/database/test/rls-whole-schema.test.ts). | Reuse authorization/revocation and DB-enforced tenant isolation, not merely framework wiring or org filters. |
| S06 | OS [hosted-attempt service](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/runs/hosted-attempt.service.ts#L1045), [Runner provider](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/runs/dkos-runner-provider.ts), [budget policy](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/runs/budget-policy.ts), [hosted tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/test/runs/hosted-attempt.test.ts). | Product admission/gateway authority and attempts. Repair propagation across the existing seam; do not copy the defect. |
| S07 | RUN [hosted bridge](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/bridge.py#L705), [CLI worker launch](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/cli.py#L519), [agents](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/agents.py), [secret-facing tests](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/tests/test_secret_leak.py), [runtime Dockerfile](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/runtime/Dockerfile). | Known host `.env.local` credential/pin gap; current SDK 1.56.0 and mocked redaction tests require real persistence regression, not a callback-only scrubber. |
| S08 | OS [run-record service](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/runs/run-records.service.ts), [run-record tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/test/runs/run-records.test.ts), [run-sync tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/test/runs/run-sync.test.ts). | Canonical identity/hash, replay/conflict, stored-record/receipt atomicity. Preserve the semantic contract even if composition is simplified. |
| S09 | OS [evidence service](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/records/evidence.service.ts), [artifact persistence tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/packages/database/test/delivery-artifacts.test.ts), [auth tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/test/auth/auth.guard.test.ts). | Independent evidence readback, immutable data and current scoped authorization; protect multi-tenant proof data. |
| S10 | OS [artifact verifier](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/runs/artifact-verifier.ts), [verifier tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/test/runs/artifact-verifier.test.ts). | Reuse quarantine, bounded parsing, ancestry/tree/hash/protected-path/secret checks and real negative fixtures; host `git bundle verify` alone is insufficient. |
| S11 | RUN [publication writer](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/delivery.py#L85), [delivery tests](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/tests/test_delivery.py). | Reuse actual host branch/draft PR/idempotent publication/lease primitives. Its `required_checks_verified: false` is not merge authorization or DK human approval. |
| S12 | OS [approvals](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/policy/approvals.service.ts), [commit](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/policy/commit.service.ts), [reconcile](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/src/policy/reconcile.service.ts), [unknown-outcome tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/apps/api/test/policy/outcome-unknown.test.ts), [merge guard](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/scripts/ci/merge-guard.mjs). | Exact digest/expiry/revocation/self-approval, idempotent Change/receipt/reconciliation, exact-head/required-app merge policy. Adapt host transport behind this authority; never use admin bypass. |
| S13 | OS [native MCP manifest](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/packages/contracts/dkos/mcp/manifest.json), [composition](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/packages/contracts/dkos/mcp/compose.mjs), [native schemas](https://github.com/data-kinetic/dk-os/tree/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/packages/contracts/dkos/schemas). | Typed API/MCP capabilities and generated/parity checks. Retain deliberate optional-feature refusal; 12 advertised native entries were not 12 operationally enabled capabilities. |
| S14 | OS [pnpm workspaces](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/pnpm-workspace.yaml), [Turbo config](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/turbo.json), [Python workspace](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/python/pyproject.toml), [check inventory](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/scripts/ci/checkset.mjs). | Starting patterns only: Python edges/test adapters are not already in Turbo. Read installed-version Turbo docs during implementation; prove coverage before selection/caching. |
| S15 | OS [ops extension README](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/python/dkify-ops/README.md), [extension boundary tests](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/python/dkify-ops/tests/test_no_core_imports.py), [standalone proof](https://github.com/data-kinetic/dk-os/blob/aa8ca1c998cc298582c5d249d2b588dcf0601a9d/scripts/local-e2e/standalone.mjs). | Optional connector through CLI contracts, released artifacts, isolated tool installs and broker-down independence. Preserve version/source stamps rather than blindly reinstalling latest dkify. |
| S16 | [Pinned admission PR #5](https://github.com/data-kinetic/dkify-runner/pull/5), exact [branch CLI](https://github.com/data-kinetic/dkify-runner/blob/fc548c735dcb641f8d0226af31497692bc316408/src/dkos_runner/cli.py). | Candidate source, unmerged: exact image/planned-feature admission and early recovery refusal. Review against resume before adoption; no automatic upstream merge. |
| S17 | [Hosted resume PR #11](https://github.com/data-kinetic/dkify-runner/pull/11), [checkpoint verification](https://github.com/data-kinetic/dkify-runner/blob/d0791c0f9b15ddd199da8d242313fcc70fa3291b/src/dkos_runner/hosted.py#L307), [resume tests](https://github.com/data-kinetic/dkify-runner/blob/d0791c0f9b15ddd199da8d242313fcc70fa3291b/tests/test_hosted_resume.py), [contract](https://github.com/data-kinetic/dkify-runner/blob/d0791c0f9b15ddd199da8d242313fcc70fa3291b/.dk/specs/012-hosted-resume/contracts/hosted-resume.md). | Candidate source, draft/unmerged: parent artifact/hash/lineage apply and checkpoint production. Partner parts/read authorization and real Docker/SDK/DKOS resume remain unproven; cross-runner resume is excluded. |
| S18 | RUN [architecture](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/docs/architecture.md), [operations/run evidence](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/docs/cli-and-operations-runbook.md), [bridge](https://github.com/data-kinetic/dkify-runner/blob/6a8b44e81200fb7d1663c658429f273d83d29b20/src/dkos_runner/bridge.py), [web source](https://github.com/data-kinetic/dkify-runner/tree/6a8b44e81200fb7d1663c658429f273d83d29b20/web). | Retain proven source capabilities and qualified UX patterns; reconcile stale README/checkpoint statements with exact source and dated evidence. Local console discovery is not tenant authorization. |

**Upstream execution references:** [OpenHands architecture](https://docs.openhands.dev/sdk/arch/overview),
[Agent Server](https://docs.openhands.dev/sdk/arch/agent-server), [hook behavior](https://docs.openhands.dev/sdk/guides/hooks),
[persistence](https://docs.openhands.dev/sdk/guides/convo-persistence), [secret registry](https://docs.openhands.dev/sdk/guides/secrets).
These explain extension seams, not deployment qualification. Hooks block on exit `2`; an error with another exit
code can be nonblocking, so required gates need independent fail-closed acceptance. Secret masking/injection is
not a raw-provider-key isolation boundary. Pin source/image/dependency identities in the plan and test the actual
artifact. A newer SDK release is a candidate repair only when qualified; it is not a free correctness upgrade.

For each adopted module, record original repo/ref/path, new owner/path, notices/license, retained tests, intentional
semantic differences and consumer/source cutover. Preserve user material and historical archives. No second active
authoring copy of a selected module or workflow engine is acceptable as an untracked long-term arrangement.

## Constraints

1. **One product direction, one execution authority.** One PRD governs outcomes; bounded specs/stages/tasks govern
   implementation. Runner advances execution; product acceptance and human decisions stay outside the agent.
2. **Fresh data, explicit preservation.** No historic DB migration is required. Do not delete internal data,
   credentials, repositories, archives or active configuration because they have no production customers.
3. **Stable external boundary.** Preserve supported distributed dkify 3.10.1 exact refs and local behavior. No
   automatic public split, source relocation, global tool overwrite or forced consumer upgrade.
4. **Inherited correctness is retained deliberately.** Schema-validated/versioned API inputs, current scoped
   authorization, tenant/RLS fail-closed behavior, append-only privileged audit/evidence, immutable artifact identity,
   governed idempotent writes, no raw provider keys in workers and no credentials in logs remain release requirements.
   Target `dk` currently has no active tags: planning proposes the constitution/gates and obtains applicable owner
   decisions; it must not claim generated setup already enforces these rules.
5. **No self-authorized success.** A model completion, mutated gate, successful upload or green partial suite is
   insufficient. Verification and approval use trusted source/contract/policy and exact current result identities.
6. **Declared ownership.** One feature/stage execution controller; isolated worktrees/containers per concurrent
   writer; exact task files and scope. No broad staging/rollback that absorbs or deletes another writer's work.
7. **Supply chain and deployment.** Pin adopted source/tools/actions/images, preserve notices and review copied
   license closure. Keep privileged credentials outside workspaces. Infrastructure goes through reviewed GitOps,
   never an ad-hoc direct apply from CI; deployment/source/secret changes require concrete authorization.
8. **Verification posture is honest.** Full is the safe default. Selection/proof/cache uncertainty, missing tests,
   errors or an unresolved trust boundary fail closed or run the real full check; they never synthesize green proof.
9. **Bounded execution and spend.** Approved limits cover all model work including judges/condensers/retries. No
   paid polling, silent model substitution, unbounded retry or treating provider estimates as billed facts.
10. **Release approval is separate from implementation.** Preserve required review/check identities and exact-head
    merge policy. No admin bypass, implicit branch-protection exception, automatic production promotion or archive.

## Out of scope

- Wholesale rewrite of dkify, Runner or the proven artifact/security/evidence controls.
- Mandatory import/rename/history migration of all eight repositories or complete v2/v3 infrastructure.
- Live historical database migration beyond explicitly selected internal configuration.
- General-purpose business/CRM/Plane integrations, the full harness marketplace, mission analytics or fleet platform.
- Mercury import, macOS/iOS signing/notarization/TestFlight and client/personal repository consolidation.
- Simultaneous task-lane speedup promises, broad autonomous swarming or every ACP backend's release qualification.
- Cross-runner/node-to-E2B checkpoint portability and automatic runtime-changing resume.
- Enabling optional config/messages/task-offer capabilities solely to make a capability list look complete.
- General-availability billing/monetization/support, public contribution sync/Copybara, immediate public projections,
  automated merge or production deployment.
- Destructive retirement, credential rotation/consolidation or upstream PR merges as an incidental side effect.

## Known answers

- **New project or DK-OS rename?** New `dk`; selectively reuse required modules with provenance.
- **First release?** The complete coding-delivery journey through governed draft PR and stored evidence.
- **Runner strategy?** Reuse the existing OpenHands-based Runner engine; repair and qualify its boundary.
- **Existing customers/data?** No production customers. Fresh product DB/configuration; preserve history read-only
  and choose internal configuration explicitly.
- **Distributed CLI?** Keep supported dkify 3.10.1 stable; a compatible successor and source projection come later.
- **Who owns shared harnesses/plugins?** Hub `harnesses/` and `plugins/`; Mercury consumes them later.
- **Build tools?** pnpm/Turborepo plus uv; one product workspace graph, complete checks first, conservative selection.
- **Outside consumers?** Versioned published packages/images, with existing immutable CLI refs preserved.
- **Acceptance environments?** Repeatable local Docker plus formal staging; a local lab alone is insufficient.
- **First concurrency level?** One qualified attempt/native route; retain existing lane/route machinery without
  inventing a second implementation or claiming concurrent performance not demonstrated by code.
- **Is a single PRD one huge implementation task?** No. This intent produces bounded feature specs and PR-sized
  stages, each with evidence. One governing product direction does not mean one all-or-nothing build/merge.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Confirm product scope/first audience or expand to external beta/GA | Operator / product owner | Specification approval; internal-first is the drafting assumption, not external launch approval. |
| Select exact source adoption and disposition of unmerged #5/#11/partner contracts | Component owners with Operator for scope changes | Before adopting candidate code; no implied upstream merge or release. |
| Approve execution target, model/provider route, aggregate/per-run spend and live credential instrument | Operator or explicitly delegated operator | Before the first paid/live qualification run; once approved, execution proceeds within the bounded contract. |
| Approve GitHub write target/account/permissions and exact proposed result | Authorized org approver / repository owner | Before governed publication; the product records exact approval and cannot invent a human decision. |
| Configure/authorize formal staging resources and deployment/GitOps/secret changes | Platform owner | After a concrete deployment plan/artifact exists; staging acceptance cannot be manufactured locally. |
| Approve scope-changing policy/tag exceptions, public exposure, compatible CLI successor, merge, production release or retirement | Applicable owner | At the reviewed decision boundary with exact source/artifact/evidence; never via a model result or stale mailbox relay. |

Routine read-only review and reversible implementation inside approved scope do not need repeated permission.
Environmental execution inputs are established before dependent live tests, not guessed from old docs or hidden
in copied `.env` files. No secret values belong in this intent, feature planning, receipts or logs.

## Open questions and execution inputs

There is sufficient product direction to specify and plan this intent. These items have explicit defaults or
execution gates; do not silently turn them into authority, widen scope or claim final acceptance without them.

1. **First audience:** confirm internal-first versus an external pilot. Default for drafting: internal team first;
   no public onboarding/billing/support commitment. An external-first choice requires a reviewed scope change.
2. **Formal staging and external-write target:** identify the supported platform profile, org/repository/App/client
   bindings, approved GitHub account/scopes and deployment owners. The plan inventories existing usable resources;
   no live deployment/publication step runs until these are concretely configured and authorized.
3. **Live execution budget/runtime pair:** choose the exact Runner/CLI/runtime/SDK artifact, model route and bounded
   spend instrument for qualification after contract/fixture tests. Defaults are stable CLI and reviewed Runner
   baseline, not latest-main resolution, a credential exception or an implicit budget. Source branches and repairs
   require an explicit compatibility decision and new artifact identity.

## Pipeline handoff

From the `dk` repository, the source entrypoint is:

```text
$dk-auto .dk/intents/001-governed-coding-delivery-monorepo.md
```

For specification only:

```text
$dk-specify .dk/intents/001-governed-coding-delivery-monorepo.md
```

Then use the normal clarify → plan → tasks → analyze → stage → implement/build → checklist flow. Read the target's
`AGENTS.md`, memory and local skill instructions first. This file is an intent, so `$dk-plan` creates a feature's
technical plan after its spec; it must not overwrite this source brief or invent an active feature here.

Downstream planning must:

1. Recheck target refs/status, preserve user setup, record source identities and classify inherited requirements.
2. Carry IR/SC IDs through user stories, requirements, tests and evidence; create a data/state model and versioned
   contracts for every external interaction. Resolve research before relying on unknown behavior.
3. Declare exact target paths, source-adoption closure, provenance/license treatment, task ownership, interfaces,
   dependencies and gates. Proposed layout above is not a preallocated task/file list.
4. Bootstrap meaningful manifests/checks/constitution before hosted admission; avoid recursive self-hosted build
   assumptions on an unborn repository. Propose enforceable principles/tags rather than silently activating them.
5. Keep one Runner controller, qualified CLI/native route and explicit product-to-attempt mapping. Reconcile
   pinned admission/resume first; preserve stronger controls instead of deleting them to make integration pass.
6. Use small PR stages, graph checks, declared verification, independent review and retained attempts. A feature
   blocked on an external decision records its precise gate and continues independent authorized work.
7. Complete G0–G6 and SC-001–SC-014 for the accepted release. An early experiment is an integration checkpoint,
   not permission to declare the end state complete or replace real runtime/staging proof with mocks.

When a feature is actually created, update `features:` with its full slug(s) and retain this intent. Ongoing progress
belongs in feature memory/checkpoints, not an accumulating execution log in this file. The final handoff reports
what was built, what was tested, immutable source/artifact identities, evidence/readback, held owner decisions and
the next concrete action without conflating implementation, publication and live release.
