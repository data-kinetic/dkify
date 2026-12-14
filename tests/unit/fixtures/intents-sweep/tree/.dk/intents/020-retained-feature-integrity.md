---
id: "020"
title: "Retained features work together without restoring unused source systems"
kind: "bugfix"
status: "draft"
owner: "Operator / Example"
created: "2026-11-04"
updated: "2026-11-04"
version: "1.0.0"
appetite: "three stages"
features: []
depends_on: ["019-open-work-closeout"]
repository: "https://github.com/data-kinetic/dk.git"
---

# Intent: repair retained feature joins, preserve source strengths, keep the hub lean

## Outcome

The retained API and standalone CLI features can be used together: valid users can propose and approve work, revoked issuing authority cannot authorize derived keys, verified planning can hand off to delivery, and settled publication reports correct run state and cost. Supported dkify installation sources work without restoring the retired upgrade engine. Every reviewed source capability has a keep, repair, intentionally removed or separately owned disposition. Safety, execution and CI prerequisites retain named owners; no unimplemented service is presented as integrated.

## Users and situation

Operator needs to test the CLI/API and distribute bounded work while keeping the monorepo simple, efficient and maintainable. An operator needs trustworthy state and evidence across planning, execution, verification and human-approved delivery. A maintainer needs the strongest applicable source implementation without reintroducing unused applications, controllers, dependencies or configuration surfaces.

## Current state (verified)

The detailed evidence, line references, reproductions, source comparisons, feature matrix, ranked register and test limits are in [the assessment](../../common/assessment-2026-11-04-feature-integrity.md). It is part of this review, not another implementation plan.

- Hub review began at `42c3989` and incorporated concurrent work through `aae83f5` on `019-open-work-closeout`; fetched main remained `fec658d`. Existing 019 tasks/decisions were preserved; no application code was changed by this review (`git status`, `git log`, `git diff 42c3989..HEAD`).
- 019 already repairs pending-proof classification, closed-stdout telemetry filtering, environment mapping and edge address on its branch. Current credential policy keeps in-cluster DSNs as cluster Secrets and external-service credentials in Doppler; draft 018 still has broader wording (`.dk/memory/decisions.md`; `common/errata/open-work-dispositions-2026-11-04.md`).
- 019 T013 records owner-authorized edge application and SAN repair as done. Argo bootstrap, credential rotation, DNS deletion and durability prerequisites are now tracked in the pre-production checklist; this audit reviewed those records without reapplying or independently probing the changes (`.dk/specs/019-open-work-closeout/verification/T013.md`; `common/pre-production-checklist.md`).
- DK-OS adoption is `aa8ca1c998cc298582c5d249d2b588dcf0601a9d`; checked source main is `b982722452e37a195bdd2739353d71850e61fe4e`, which adds issuer-standing security checks. Hub maps human and key identities differently, preventing a verbatim port (`tools/adoption/records/auth.json`; origin Git inspection; assessment FI-03).
- dkify import/source main is `f53c08c43f048fe5d9fc36c5a97cae4cb6aed356`; there is no newer source main to import. Real temporary Git fixtures reproduce dirty-symlink rollback corruption, protected green outputs left uncommitted, hub-subdirectory upgrade failure and annotated-tag failure (`packages/py/dkify/src/dkify/{taskrun,upgrade}.py`; assessment FI-01/FI-02/FI-10/FI-11).
- The Runner's actual origin is `data-kinetic/dkify-runner@6a8b44e81200fb7d1663c658429f273d83d29b20`; source main is `c1a98f8599af256e54c2e97b1dbe36260fb0fcee`. Similar `dk-os-runner-*` checkouts are DK-OS snapshots. Canonical replay mismatch, unproven teardown and ignored direct resume were reproduced; source checkpoint recovery has a different contract (`tools/adoption/records/dkos-runner.json`; assessment FI-06/FI-07/FI-15).
- Real API service/guard characterizations reproduce issuer-revocation bypass, rejection of valid non-UUID OIDC actors, completed planning blocking delivery, committed publication leaving Run reviewed, and measured gateway spend disappearing from Receipt (`apps/os-api/src/{auth,policy,runs,costs}/`; assessment FI-03/FI-04/FI-05/FI-12/FI-13).
- Disposable Turbo experiments show root verdict-schema edits invalidate no sampled test task; producer edits miss consuming dkify tests; actual e2e test remains cacheable. Literal proof selectors omit root locks/workflows/gates. CI reporting can combine old artifacts and unrelated run metrics (`turbo.json`; `.github/workflows/ci.yml`; `packages/py/dkify/src/dkify/report.py`; assessment FI-08/FI-09/FI-14).
- Inventory/adoption checks pass across 13 packages. Focused suites passed: Node 248, conformance 36, dkify 152, API/packages 520, Runner/factory 122 plus 148 in a distinct suite. Characterizations expose missing coverage despite those passes. Full runtime/deployed proofs were not run; the assessment records the one self-cleaning Docker test and all limits (`common/assessment-2026-11-04-feature-integrity.md`, validation).

## Workstreams

### W1. Restore consistent actor identity and issuer authority (P1)

- **Problem:** Valid OIDC subjects authenticate and plan but cannot propose/approve publication; issued API keys retain authority after issuer revocation or downgrade (FI-03/FI-04).
- **Do:** Reuse `userIdForSubject` for session actors/reviewers and normalized self-approval comparisons; preserve key IDs and relevant raw audit identity. Adapt source issuer-standing semantics through the existing key record, verifier and directory. Use org-scoped lookups and bounded visited-chain checks; refuse missing, revoked, expired, downgraded, cyclic, ambiguous or unreadable authority. Keep current scopes and human-only decisions.
- **Don't:** Copy the source's Clerk/UUID assumption, broaden scopes, add another identity service, migrate every principal format or restore excluded OAuth/community surfaces.
- **Done when:** `test_oidc_publication_identity` covers actual dev-idp subjects through distinct-person proposal/approval and self-approval refusal. `test_key_issuer_standing` proves valid human/key chains and each refusal, including cross-org, depth/cycle and revoked parent cases. Existing direct-key revocation and UUID controls remain green.
- **Risk:** High: authorization and actor identity; independently judge the exact tested head.

### W2. Complete planning, delivery and receipt joins (P1)

- **Problem:** Completed planning is counted as live duplicate work; successful publication never settles the business Run; Receipt filters away measured gateway cost (FI-05/FI-12/FI-13).
- **Do:** Make duplicate-work checks distinguish completed planning from active planning/delivery without globally removing reviewed protection. Record trusted publication transitions alongside existing Change/Receipt transactions, including reconcile; unknown outcomes remain unsettled. Reuse total cost projection that includes measured gateway spend once and keeps per-role estimates distinct.
- **Don't:** Seed away the planning handoff, add a second scheduler/state store, infer delivery from agent success, synthesize spend or replace slim claim/write/receipt/readback behavior.
- **Done when:** `test_planning_to_delivery` actually finishes verified planning, approves its scope and admits delivery on the same set; active planner and live-delivery controls refuse. `test_publication_readback_and_cost` proves normal/recovered delivery, one publication on replay, actual captured measured cost, unknown/estimated separation and no double counting. Failed/unknown publication cannot report delivered.
- **Risk:** High: concurrency, transactional lifecycle and durable cost evidence.

### W3. Restore supported standalone installation sources (P1)

- **Problem:** Documented hub-subdirectory upgrades and annotated version tags fail; the bare compatibility script selects 3.10.1 while requiring 3.20.1 (FI-10/FI-11/FI-18).
- **Do:** Preserve repository/subdirectory/candidate identity while staging the hub package; use peeled commit identity for annotated tags. Keep the explicit tag-versus-branch rule and existing reinstall/stamp machinery. Make the operator compatibility default match the actual hub source contract while preserving CI's correct override.
- **Don't:** Restore transactional upgrade journals/recovery/TUI, create a second installer, relax candidate identity or test solely with Git identity mocked to one SHA.
- **Done when:** `test_upgrade_real_source_shapes` covers standalone root, hub subdirectory, deliberately unstamped plain export, lightweight/annotated tag and tag/branch collision policy using real temporary repos. Mismatched or unresolvable Git-backed candidate identities refuse before installation. The documented compatibility command and CI override target the intended version; existing standalone controls pass.
- **Risk:** Medium: installation and trust identity. Test staging without altering the operator's real installation.

### W4. Preserve the useful source closure and make assets truthful (P2)

- **Problem:** Adapted provenance omits retained semantic changes; broad old lessons and draft instructions misdescribe current code/decisions. A baseline-cache helper is described as attempt signing (FI-16/FI-19).
- **Do:** Reconcile Runner adoption differences with exact tasks/commits/tests, retaining its original baseline and one authoring source. For touched assets, record retained/removed/pending status and current owner. Align 018 with current credential homes and 019 repairs. Correct attestation wording to the actual hash-bound baseline cache; identify any separately required authenticity evidence explicitly. Keep the reviewed feature matrix as the restoration boundary.
- **Don't:** Reintroduce dropped assets to achieve file-count parity, generate duplicate supporting documents, restore unused source apps or invent a signing service from a module name.
- **Done when:** `node tools/adoption/check.mjs` passes; each retained semantic delta has a source/task/test disposition. A source-linked review confirms instructions agree with actual behavior and dated decisions. Actor/auth, runtime/image and API contract identities remain traceable. Known historical records stay historical instead of being silently rewritten.
- **Risk:** Medium: incorrect provenance can hide future drift or revive obsolete scope.

### W5. Enforce predecessor safety and evidence gates without duplicate work (P1)

- **Problem:** Fixing API joins alone does not make unattended task execution, legacy hosted recovery or cached proof trustworthy.
- **Do:** Supply this assessment's exact cases to existing owners: 008 owns typed rollback and same-candidate commits (FI-01/FI-02); 017 owns consumed-input hashes, actual e2e cache settings, proof scopes and exact CI artifact/run linkage (FI-08/FI-09/FI-14); 018 owns canonical admission, confirmed teardown and unsupported-resume refusal/qualification (FI-06/FI-07/FI-15). Keep held capabilities unavailable until qualified. Record the tiny empty-environment source fix (FI-17) as lower-priority legacy maintenance, not a source-tree import.
- **Don't:** Extend the retiring Runner, import its controller, change merge policy or claim predecessor defects are repaired because this intent's own tests pass.
- **Done when:** `test_task_snapshot_types`, `test_verified_tree_is_committed`, and boundary/CI controls have accepted evidence from their owners or explicit holds with release conditions. No unattended run crosses an open safety gate. Exact replay launches once; changed admission conflicts; failed stop reserves resources; unsupported resume cannot silently start fresh.
- **Risk:** High: false green, data loss and continuing compute. These are release dependencies, not hidden work inside 020's appetite.

## Constraints

- Three hub implementation stages: **A** W1 authority/identity; **B** W2 actual workflow/receipts; **C** W3 standalone delivery plus W4 evidence. Include characterization tests before each repair. W5 is supplied by existing owners outside this budget; no cross-repository PR is counted as part of a hub stage. Split before code if concrete tasks exceed three reviewable PRs.
- Global order: close 008's data-safety release conditions before unattended task work; repair authorization and blocked API flow; restore install compatibility; consume 017/018 evidence before connected concurrency. API/unit development can proceed while runtime is held. 019 must land or its accepted changes be explicitly accounted for; do not duplicate its four repairs.
- Preserve the spec's five terms, single controller, offline dkify, append-only evidence, forced RLS, schema validation, idempotency, trusted-base checks and two-person approval. `dkify task verify` and CI use configured gates; every behavior change has a passing control and failing regression case.
- No broad refactor, framework replacement, file moves, new runtime services, speculative abstraction, dependency expansion or automatic deprecation reversal. Reuse an existing helper/projection before authoring another. Pin and review any selected source patch; update adoption provenance and retained tests with it.
- Runtime stays on Docker/OpenHands under 018, using scoped expiring LiteLLM lane keys. No provider/control/GitHub write credential reaches a guest. A narrow compatible execution-component fork remains available for a demonstrated gap; no Enterprise/controller clone follows from this assessment.
- Preserve owner-approved replay-gates-merge/proof-gates-publication and current credential homes: cluster-generated DSNs stay cluster Secrets; external-service credentials use Doppler. Runtime pins stay required in unavailable profiles because verification consumes them.
- Preserve parallel/user edits and origin checkouts. Verification with rollback runs only in disposable repositories until its safety requirements are proven. No paid execution, remote writes, deployment or credential rotation is authorized by writing this brief.

## Out of scope

- Restoring Studio/Canvas, benchmark assets, issue intake, trace exporters, rename aliases, full legacy scopes/community/OAuth, marketplace producer or transactional upgrade engine.
- Building deferred UI/MCP/catalog/plugin/harness/desktop surfaces solely to reproduce source breadth or make a capability flag true.
- Implementing factory orchestration, hosted resume, cache infrastructure or infrastructure promotion again inside 020; their assigned owners retain them.
- Runtime/production activation, new infrastructure purchase, unrelated cleanup or premature Runner retirement.

## Known answers

- **Best implementation:** retain the lean hub architecture and repair broken joins. DK-OS supplies a narrowly adaptable issuer-standing fix; its larger application closure is unnecessary. dkify has no newer source main to import; restore only demonstrated lost compatibility. Runner source resume is a different contract and remains design/test evidence.
- **Preserved behavior:** generic OIDC, org-scoped keys, forced RLS, artifact quarantine, trusted verification, claim/write/readback/reconcile, source-separated costs, offline intents/tasks/graphs/stages and opt-in connection stay. A source feature is not restored without a current consumer and acceptance requirement.
- **Evidence:** static inventory or passing unit suites do not prove runtime integration. Capability listing reflects registered routes, not proof that every client surface is deployed. A real no-model fixture must traverse the repaired joins; actual model/GitHub/OpenHands qualification remains with existing approved scopes.
- **No false completion:** code-ready, merged and runtime-observed are separate. Keep legacy hosted execution unavailable when its admission/lifecycle invariants are unproven; any narrowly necessary legacy safety exception is an explicit reviewed maintenance scope, not broad permission to extend it.

## Decisions only a person makes

| Decision | Who | When it comes up |
|---|---|---|
| Accept the ranked restoration boundary and any split required by task sizing | Operator | Before implementation; no unused source feature returns by default |
| Authorize a necessary legacy safety maintenance exception | Operator | Only if an actively used path cannot be safely held; successor implementation remains preferred |
| Expand paid-run, repository-write, infrastructure or production scope | Operator | Separate from this document; reuse applicable existing approvals without repeated prompts |

## Verification

- `./.venv/bin/dkify intent check 020` passes; planning uses the current workspace CLI and declares every touched file, consumer, lock/schema copy and meaningful acceptance test before execution.
- Preserve the feature matrix and pair each repaired behavior with its source/ref, observed failure, minimal change and passing control. Re-run appropriate existing suites once; broaden only for changed risk or an unresolved failure.
- Add a real API/database fixture for OIDC actor mapping, issuer revocation, completed planning → approved delivery, publication/reconcile state and actual captured cost. It must not seed away those transitions. No-model external boundaries suffice for initial correctness.
- Exercise supported installation sources in temporary homes/repos. Compare actual verified/committed trees and typed rollback boundaries under 008; caller-controlled checks cannot authorize themselves.
- Before connected release, join 008/017/018 evidence for source/runtime identity, task ownership, canonical retries, cleanup, cache/proof scope, cost and independent same-head review. Open holds remain visible; no blank or skipped proof becomes a pass.
- Supporting evidence stays in `common/` or the owning feature's verification directory; no second permanent test engine or report service is added.

## Open questions

1. Can all directly owned repairs fit three reviewable hub PRs? Default: plan A/B/C as above; split before code if issuer-chain adaptation or real integration proof exceeds the appetite. Never remove controls to fit.
2. Is any legacy hosted Runner actively relied upon while its invariants are open? Default: keep unsafe/unsupported capabilities held and repair the successor adapter; request a maintenance exception only for a verified active need.

## Behaviour (kind: bugfix)

- **Current:** The assessment's disposable/service fixtures reproduce the ranked safety, identity, planning, publication, cost and installation defects despite passing existing focused suites.
- **Expected:** Retained features compose under the existing authority and verification contracts. Valid flows complete, invalid authority/replays refuse before side effects, output identity matches committed evidence, and unavailable features say so honestly.
- **Unchanged:** Deliberate exclusions stay absent; standalone/offline behavior, current scopes, human approval, RLS, append-only evidence, source-separated costs and accepted publication policy remain enforced. Performance work remains measured and owned by 017.
- **Candidate causes (confirm before fixing):** Identity/storage adaptation, independently implemented lifecycle/projection rules, overly broad duplicate-work predicates, lost Git source identity/peeling, and incomplete evidence boundaries. Re-run the exact characterization against the implementation base before changing code.
