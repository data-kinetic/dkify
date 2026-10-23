# Feature specification: Prepare dkify for public use

**Feature**: `823-public-readiness` · **Branch**: `823-public-readiness` · **Created**: 2026-10-22
**Input**: `.dk/intents/017-public-readiness-and-repository-cleanup.md`, document 1.2.0. Nick requested dk-auto after a conditional review of PR #806. This run plans the brief; it does not authorize cleanup, settings changes or publication.

## User scenarios

### US1 — Preserve work before changing the publication surface (P1)

The maintainer can account for source, history, dirty worktrees and hosted material and recover retained originals. This comes first because later actions depend on an accurate, recoverable scope.

**Independent test**: Inventory a disposable multi-worktree repository, back it up privately and restore representative committed and uncommitted work.

**Acceptance scenarios**:

1. Given tracked, untracked, ignored and unique-ref material, when inventory finishes, then every candidate has a recorded identity and disposition or blocker.
2. Given a backup, when restoration is proved, then representative refs, bytes, executable modes and dirty/untracked work match; incomplete recovery prevents removal.

### US2 — Agree publication boundaries and unresolved rights (P1)

The owner receives a concrete scope/rights/contact/container decision packet. This precedes cleanup because a license file and passing tests cannot establish other people's rights.

**Independent test**: A packet missing a required actual decision remains unapproved.

**Acceptance scenarios**:

1. Given existing licensing and dkav3 approvals, when preparing the packet, then those answers are retained and only unresolved decisions are requested.
2. Given a changed source or decision scope, when an earlier approval is checked, then it cannot authorize the changed items automatically.

### US3 — Present a concise, portable source tree (P1)

Contributors find supported source, useful tests and guidance without private operational state or obsolete handoffs. Cleanup must follow the approved disposition and preserve retained integrations.

**Independent test**: Compare a clean checkout with its approved manifest and prove affected references/scaffolding/container behavior.

**Acceptance scenarios**:

1. Given approval and proven backups, when selected cleanup runs, then only approved exact items change and originals remain recoverable privately.
2. Given retained container tooling, when its approved location changes, then current builds and reproduction of older supported refs remain valid.

### US4 — Bound distributions and preserve honest build identity (P1)

Installers receive required assets/licenses without internal state. Approved stamped source retains the same version and full commit through supported build routes.

**Independent test**: Build direct and source-rebuilt distributions in isolation, inspect their contents, install them and compare identities/user-file preservation.

**Acceptance scenarios**:

1. Given an approved payload manifest, when distributions are built, then excluded internal content is absent and every required runtime/licensing asset is present.
2. Given valid stamped input, when either route is installed, then the same intended version/full commit is reported; absent or invalid identity never becomes a fabricated current commit.

### US5 — Install and contribute without organization infrastructure (P1)

A public user follows accurate onboarding, chooses an agent and finds maintained contribution/security routes. Preparation must remain truthful while access is restricted.

**Independent test**: Follow the source-install/initial-workflow instructions without organization credentials in isolated environments.

**Acceptance scenarios**:

1. Given public source, when an unauthenticated user follows the normal workflow, then installation/use requires no private integration or GitHub CLI authentication.
2. Given restricted source before cutover, when the instructions are read, then access requirements, supported versions and unproven image/package availability are described accurately.

### US6 — Review history and hosted material before exposure (P1)

The owner receives bounded, redacted credential/private-content/rights coverage of every proposed exposed surface. Tree cleanup cannot substitute for this review.

**Independent test**: A seeded historical credential, undisposed rights finding or inaccessible exposed surface prevents complete clearance.

**Acceptance scenarios**:

1. Given an explicit exposure set, when dedicated pattern/entropy scanning and manual content/rights review finish, then every finding has a disposition without raw matches entering public evidence/output.
2. Given unavailable coverage, when readiness is assessed, then the affected exposure stays blocked unless an approved, verified alternative keeps it out of publication.

### US7 — Retire only approved obsolete refs/worktrees (P2)

Maintenance clutter is reduced while unique work, published pins and unresolved features remain intact. This follows backup and history decisions.

**Independent test**: Change an approved candidate's ref tip or dirty contents and verify retirement stops.

**Acceptance scenarios**:

1. Given unchanged approved candidates and recovery proof, when retirement runs, then only approved obsolete items are removed and retained items have named purposes.
2. Given held PR #806 or release/security/published refs, when dispositions are prepared, then they remain protected unless individually resolved by the owner.

### US8 — Isolate public contributions and prove the final project (P1)

Public contributions cannot obtain internal runners or privileged credentials, and enforceable checks protect final source. Isolation must survive a hostile workflow-routing edit.

**Independent test**: Exercise effective access rules, a failing protected-branch check, supported-platform smokes and final-head/post-merge integration/image/budget checks.

**Acceptance scenarios**:

1. Given untrusted code that edits workflow routing, when it requests execution, then owner-controlled access boundaries prevent internal runner/privileged-secret access.
2. Given final merged preparation source, when verification finishes, then integration and affected image checks pass; advisory/unsupported checks retain their declared status.

### US9 — Perform a separately approved public cutover (P1)

The owner approves the exact exposure after current evidence is complete, then verifies real anonymous use and fork behavior. Publication is a separate decision from preparation merges.

**Independent test**: Missing/stale/mismatched authorization leaves visibility unchanged; failed post-cutover proof follows the approved containment procedure.

**Acceptance scenarios**:

1. Given current evidence and exact identities, when repository exposure is explicitly approved, then only that authorized exposure changes; package visibility/releases remain separate.
2. Given conversion, when actual anonymous clone/install and fork-isolation tests run, then behavior matches the approved procedure before ordinary public execution opens.

### Edge cases

- Ref, PR or dirty-worktree drift invalidates the affected action's inventory/approval; refresh it first.
- A backup inside a publication worktree or an un-restorable copy cannot authorize removal.
- Restricted history at a published pin is preserved privately while the owner selects a compatible strategy; no implicit rewrite.
- Scanner/API/log/attachment unavailability is incomplete coverage, never a successful clearance.
- Earlier valid grants and independent third-party notices remain effective; directory association does not establish ownership.
- Public-only fork controls require an approved restricted-execution conversion procedure and an actual post-cutover fork test.

## Requirements

### Functional requirements

- **FR-001**: Inventory every tracked path, untracked/ignored candidate, ref/tag, worktree, PR and proposed hosted surface at exact observed identities. *(US1)*
- **FR-002**: Preserve necessary refs and non-Git/dirty work privately and prove representative byte/mode/ref restoration before removal. *(US1)*
- **FR-003**: Bind dispositions, approvals and proof to reviewed identities/scope; stop on drift. *(US1, US2, US7, US9)*
- **FR-004**: Retain existing license/holder/dkav3 answers and resolve remaining contributor/import, transcript, optional dependency, contact/ownership and container questions through actual owner decisions. *(US2)*
- **FR-005**: Keep backups, raw findings, host/worktree details and restricted content out of publication source, ordinary output and public evidence. *(US1, US2, US6)*
- **FR-006**: Remove only approved private/obsolete current-tree material while retaining runtime assets, useful tests, active work and generic consumer seeds. *(US3)*
- **FR-007**: Prove affected references and supported container behavior, including older supported ref reproduction, after approved consolidation. *(US3)*
- **FR-008**: Bound both distribution payloads explicitly and retain all required runtime assets and applicable licenses/notices. *(US4)*
- **FR-009**: Preserve valid intended version/full-commit identity across direct and source-rebuilt installs; do not invent missing identity. *(US4)*
- **FR-010**: Prove isolated installation/setup/agent regeneration preserves user-owned memory and overrides. *(US4, US5)*
- **FR-011**: Provide accurate source onboarding without private prerequisites when public, retaining truthful interim access/image-availability statements. *(US5)*
- **FR-012**: Provide owner-approved security reporting, maintainers, contribution guidance and issue/review templates respecting outside human rights/attribution. *(US5)*
- **FR-013**: Perform dedicated redacted history/ref pattern-and-entropy scanning plus manual private-content/rights review over the exposure set. *(US6)*
- **FR-014**: Inventory/review hosted logs, artifacts, issue/PR attachments and obtainable PR refs; record missing coverage and each finding's disposition. *(US6)*
- **FR-015**: Retire only individually approved unchanged candidates after backup/history decisions; preserve unique work, published pins, release/security refs and held PR #806. *(US7)*
- **FR-016**: Enforce public isolation through owner-controlled runner/access boundaries as well as workflow routing/minimal privileges. *(US8)*
- **FR-017**: Configure/prove actual required checks, review/security settings and supported fork controls under explicit owner authorization. *(US8)*
- **FR-018**: Pass final-head and post-merge full integration, affected image checks, serial budgets and supported-platform installation proofs without weakening gates or promoting the canary implicitly. *(US8)*
- **FR-019**: Require final exact-scope owner authorization for repository conversion; package exposure is separate. *(US9)*
- **FR-020**: Prove real anonymous use and fork isolation after authorized conversion, with an approved failure response. *(US9)*
- **FR-021**: Preserve dependency/startup/core limits and the publication freeze; no other-repository writes, credential rotation, host changes, history rewrite or rights waiver by implication. *(US1–US9)*

### Key entities

- **Inventory snapshot**: time, immutable identities, complete private item list and public-safe totals.
- **Disposition manifest**: retain/move/private-archive/remove proposals, reasons, dependencies and proof.
- **Backup proof**: private originals, hashes/modes and restoration evidence tied to the protected snapshot.
- **Approval record**: actual decision, exact scope/digest, restrictions, time and drift invalidation.
- **Clearance finding**: opaque identifier, category, scope reference, private evidence and reviewed disposition.
- **Verification record**: source/ref bindings, checks, coverage limits, failures and evidence links.
- **Cutover packet**: approved exposure set, completed gates, separate decisions and containment procedure.

## Success criteria

- **SC-001**: Every tracked path/discovered candidate has a disposition or explicit blocker; none is silently omitted.
- **SC-002**: Representative restoration reproduces refs, bytes, modes and dirty/untracked material before removal.
- **SC-003**: Missing approval, changed identity and invalid backup controls are refused.
- **SC-004**: Approved checkout/distribution manifests retain required assets and exclude operational/private material.
- **SC-005**: Both install routes retain stamped version/full commit and preserve user-owned files.
- **SC-006**: Public onboarding succeeds without organization authentication; interim instructions remain accurate.
- **SC-007**: Findings have reviewed dispositions or block affected exposure; public evidence has zero raw matches.
- **SC-008**: Remaining refs/worktrees have purposes, retirements are recoverable and protected work/pins survive.
- **SC-009**: Actual untrusted forks cannot obtain internal/privileged access, and failed required checks block integration.
- **SC-010**: Final-head/post-merge integration/image checks and serial budgets pass on recorded identities.
- **SC-011**: Exposure stays unchanged until exact authorization; actual anonymous/fork proofs and acceptance follow.
- **SC-012**: No dependency/budget/release-policy exception or unrelated repository mutation is introduced.

## Assumptions

- Use the current main baseline and refresh observations before execution; the intent's older audit is historical.
- Use small repo-only stdlib maintainer tooling and existing build/workflow patterns, without new runtime commands or dependencies.
- Preserve existing valid installer/image build stamps through both distribution routes; unstamped inputs remain honestly unstamped rather than inventing identity.

## Clarifications

### Session 2026-10-22

- Q: Which audit state should execution trust? → A: Refresh current exact identities; retain old counts only as dated history. (source: assumption) — The planning observations already differ from the brief's baseline.
- Q: Should readiness become a new product command or service? → A: Use repo-only stdlib maintainer tooling and existing build/tests; keep the portable CLI unchanged. (source: assumption) — This is repository maintenance, not a new consumer capability.
- Q: What identity must a rebuilt source distribution preserve? → A: Preserve the existing valid full stamp supplied by the canonical installer/image source; never synthesize a commit for an unstamped archive. (source: assumption) — Fixes the measured loss without a new runtime/version contract or custom build dependency.
- Q: Must planning choose legal/security/deletion/exposure decisions now? → A: Prepare concrete packets and explicit held execution gates; no choice is approved by dk-auto. (source: brief) — Intent 017 reserves these decisions to Nick after evidence exists.
- Q: What is proposed for the optional container? → A: Retain it and plan coherent relocation with old-ref reproduction, conditional on Nick's W2 disposition. (source: brief) — Follows the brief's recommended target without assuming permission to move or retire it.
