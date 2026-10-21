# Feature specification: Guided upgrade and repository alignment

**Feature**: `821-guided-upgrade` · **Branch**: `821-guided-upgrade` · **Created**: 2026-10-21
**Status**: Design/build approved by Nick on 2026-10-21, followed by local closure, initial 17,350 and additional 18,350-line cap approval. Startup/dependency limits and real-machine upgrade consent remain in force.
**Input**: Review a guided upgrade command that discovers the latest upstream tool, installs it, migrates supported formats, offers upgrades of registered projects, aligns configuration and agents using doctor and a skill, and finishes with a separate memory/principles audit. Research and plan before seeking approval.

## User scenarios

### US1 — Understand an available upgrade (P1)

A maintainer wants to know what changed and what the upgrade affects before changing the machine or a repository.

**Why this priority**: A preview is useful independently and establishes the evidence required for installation.
**Independent test**: Inspect a machine with two registered projects and a newer upstream commit without changing its installed tool or project files.

**Acceptance scenarios**:

1. **Given** an installed build and a newer upstream commit with the same version number, **When** the maintainer checks for updates, **Then** the preview identifies the commit change and its source.
2. **Given** registered projects with custom settings, **When** the maintainer requests a plan, **Then** it shows changed effective defaults, configuration origins, proposed file actions and unresolved items for each selected project.
3. **Given** an unavailable upstream or an installation of unknown provenance, **When** discovery runs, **Then** it reports the missing evidence without treating the machine as current or replacing the installation.

### US2 — Upgrade the shared tool with recoverable activation (P1)

A maintainer wants to install an approved target without losing the ability to diagnose or recover from failure.

**Why this priority**: The runtime and hook entry point are shared, including by projects omitted from file migration.
**Independent test**: Inject installation and activation failures in an isolated machine and recover the prior verified installation.

**Acceptance scenarios**:

1. **Given** a reviewed target and validated recovery material, **When** installation proceeds, **Then** the activated build matches the reviewed commit and can run independently of the replaced process.
2. **Given** active work in a registered repository or one of its worktrees, **When** shared activation is proposed, **Then** activation waits for the maintainer to stop that work and pass a fresh check.
3. **Given** a failed activation, **When** recovery runs, **Then** the result identifies restored, conflicting and unresolved surfaces without overwriting subsequent user edits.

### US3 — Align selected registered projects (P2)

A maintainer wants to select one or all eligible registered projects, review changes and advance supported settings and generated files together.

**Why this priority**: The existing installer already syncs registered projects; the value is deliberate selection, complete accounting and recoverability.
**Independent test**: Upgrade a mixed fleet containing clean, customized, inaccessible, legacy and active projects, with an explicit outcome for each.

**Acceptance scenarios**:

1. **Given** eligible registered projects, **When** the maintainer chooses all, **Then** the plan includes each eligible project and lists exclusions and their reasons before confirmation.
2. **Given** edited generated files, user-owned policy and custom configuration, **When** migration runs, **Then** ownership and explicit migration rules determine actions, with unresolved content preserved for review.
3. **Given** new supported agent types or configuration choices, **When** alignment is offered, **Then** the maintainer can review available choices and provenance without silently installing agents or changing model/cost/trust decisions.
4. **Given** old formats or obsolete owned directories, **When** alignment runs, **Then** only a supported, reviewed migration advances them; unknown content remains and is reported.

### US4 — Use a guided terminal experience (P2)

A maintainer wants a selectable, readable terminal flow, while automation needs the same plan and outcomes without prompts.

**Independent test**: Complete selection, preview and confirmation in an interactive terminal; obtain equivalent structured results in a non-interactive process.

**Acceptance scenarios**:

1. **Given** an interactive terminal, **When** upgrade starts, **Then** the maintainer can select projects, inspect changes, go back or cancel before applying.
2. **Given** redirected input or structured output mode, **When** a command needs a decision, **Then** it exits with instructions rather than waiting for input.

### US5 — Review alignment and memories with agent judgment (P2)

A maintainer wants help resolving alignment findings and identifying stale or contradictory memory, without treating policy as disposable scaffolding.

**Independent test**: Run the proposed skills against seeded memory contradictions and a configuration conflict; obtain evidence-linked recommendations while preserving the files until separately approved.

**Acceptance scenarios**:

1. **Given** unresolved upgrade findings, **When** the alignment skill runs in the maintainer's agent session, **Then** it explains findings, proposes scoped repairs and verifies approved repairs through supported tooling.
2. **Given** inherited and repository-specific policy, **When** the memory audit runs, **Then** it reports scope, authority, evidence and actionable recommendations, distinguishing measured enforcement from manual policy.
3. **Given** a recommendation to rewrite or archive memory, **When** the audit completes, **Then** it leaves source memory unchanged pending separate approval.

### Edge cases

- Upstream authentication fails, a ref moves between preview and apply, or the installed build has no reliable source receipt.
- A version stays unchanged while templates change; machine-shared templates belong to a different build.
- A registry entry is offline, duplicated, symlinked, a worktree, a scratch checkout or no longer a dkify project.
- A plan becomes stale, another upgrader starts, disk fills, the terminal disappears or a process is killed between writes.
- A project has dirty overlapping files, modified stale renders, corrupt ownership records, unknown keys or locked settings.
- A hook needs renewed trust, a configured agent is absent, or a validation command fails.
- A legacy project needs an archived bridge; a prior version cannot interpret a newly migrated format during rollback.

## Requirements

### Functional requirements

- **FR-001**: Discovery MUST identify installed and target source, version and commit, including same-version updates and unavailable evidence. *(US1)*
- **FR-002**: Preview MUST account for machine impact, effective setting changes, selected projects, exclusions and per-file actions before consent. *(US1, US2, US3)*
- **FR-003**: Application MUST use the reviewed immutable target, reject stale inputs and require explicit consent for shared activation and selected mutations. *(US1, US2, US4)*
- **FR-004**: Activation MUST retain and validate recovery material before replacing the tool, record durable progress, and support safe resume or conflict-aware recovery. *(US2)*
- **FR-005**: Inventory MUST use registered projects, retain unreachable entries, distinguish worktrees from scratch checkouts and block shared activation while known active work remains. *(US2, US3)*
- **FR-006**: Migration MUST preserve user-owned content and apply only supported, ownership-proven actions; every proposed deletion or move MUST have a restorable backup. *(US3)*
- **FR-007**: Settings review MUST account for inherited defaults, explicit values, origin, server locks, supported choices and deprecated or unknown entries without erasing customization. *(US1, US3)*
- **FR-008**: Agent alignment MUST offer target-supported choices and identify missing binaries and trust steps without silently altering provider installations, credentials or model selections. *(US3)*
- **FR-009**: Doctor diagnostics MUST support stable machine-readable findings and post-upgrade validation; warnings, refusals and missing proof MUST remain visible. *(US1, US3, US5)*
- **FR-010**: Interactive and automated interfaces MUST share the same plan, consent rules and outcomes, including cancellation before mutation. *(US4)*
- **FR-011**: A dedicated alignment skill MUST guide review and verification in the current agent session without a nested agent execution service. *(US5)*
- **FR-012**: A separate memory audit skill MUST produce evidence-linked recommendations for memories, principles, constitution, decisions and related instructions without changing them by default. *(US5)*
- **FR-013**: Completion MUST enumerate verified, deferred, blocked, awaiting-trust and failed outcomes and provide next actions, including the optional memory audit. *(US2, US3, US4, US5)*
- **FR-014**: Supported format upgrades MUST be explicit; unsupported legacy formats MUST be identified with a documented bridge or manual route, without claiming universal conversion. *(US3)*

### Key entities

- **Target**: The current installation and proposed immutable upstream build, with provenance and compatibility evidence.
- **Upgrade plan**: Reviewed machine and project actions, input fingerprints, exclusions and consent scope.
- **Project assessment**: Registration, checkout identity, activity, settings, ownership and findings for one project.
- **Recovery journal**: Durable action progress and private restoration material.
- **Finding/recommendation**: Evidence, severity, scope, proposed action, authority and verification needed.

## Success criteria

- **SC-001**: Every project in a test inventory appears exactly once as selected or explicitly excluded; no unreachable registration is lost.
- **SC-002**: Preview fixtures change zero installed-tool, configuration or project-content bytes; explicitly requested plan/cache artifacts are the only writes.
- **SC-003**: Preservation fixtures retain all user-owned or conflicting bytes, and every selected setting and file receives a classified outcome.
- **SC-004**: Every injected failure at a declared mutation boundary resumes safely or yields a precise recovery/conflict result; no unverified restoration is reported as successful.
- **SC-005**: Identical inputs and target produce an identical canonical action digest; a repeat application of a completed plan produces no further migration changes.
- **SC-006**: Both terminal and structured-output scenarios exercise selection, refusal, cancellation, partial completion and recovery without hanging.
- **SC-007**: Memory-audit fixtures identify planted contradictions with evidence and leave all audited source bytes unchanged.

## Assumptions

- Nick approved dk-auto, staging/building, then local closure and the offered 17,350-line cap (+2,000) on 2026-10-21. Nick then approved the concrete 18,350 proposal (+1,000), recorded and verified at T022. Real installation/fleet mutations and source-memory repairs still require their concrete reviewed workflow; no further increase is granted.
- The first supported automatic migration scope is modern TOML projects and supported installer-managed installations. Historical YAML adoption is a separately gated bridge.
- “Latest” follows the repository's current main-based distribution policy. Tags or an exact commit may be selected deliberately; GitHub Releases are not the default channel.
- “Fast forward” means advancing managed formats and files, not pulling branches or rewriting project Git history.
- Registered repositories are the inventory boundary. The feature does not scan the home directory or promise compatibility for unknown external consumers of the shared runtime.
- Existing behavior and gaps are grounded in [upgrade facts](../../ground/upgrade.md); proposed changes are not descriptions of shipped behavior.

## Clarifications

### Session 2026-10-21

- Q: May the agent proceed beyond research? → A: Run dk-auto, stage and build this feature. (source: user) — Nick approved the proposal and requested execution.
- Q: Should an unknown or unsupported installation be replaced automatically? → A: Keep it preview/manual until recovery is proven. (source: assumption) — Preserves the proposal's supported-installation boundary.
- Q: May building increase the core cap or add a UI dependency? → A: No; retain existing limits and make any measured allocation decision an explicit owner gate. (source: assumption) — The build approval grants no new numeric budget or dependency exception.
- Q: Should tests upgrade the real installed CLI or registered repositories? → A: Use isolated tool/bin/home/cache directories and synthetic repositories only. (source: assumption) — End-to-end recovery can be proven without mutating Nick's installation.
- Q: What if default stage closure asks for confirmation? → A: Keep the configured ask behavior unless Nick explicitly allows local closure. (source: assumption) — A pending asynchronous question offers that choice while planning continues.

### Session 2026-10-21 — owner follow-up

- Q: May green stages close locally? → A: Yes. (source: user) — Nick answered “1 - yes”; no PR merge is claimed.
- Q: Preserve 15,350 or authorize 17,350 for this feature? → A: Authorize the increase to 17,350 (+2,000 maximum). (source: user) — Nick answered “2 auth increase”; startup/dependency limits remain unchanged.

### Session 2026-10-21 — allocation extension

- Q: Approve18,350 (+1,000) tocontinue? → A: “continue with $dk-build to complete the work”. (source: user) — Exact proposal approved; T022 verified6ec0dc35. Other boundaries unchanged.
