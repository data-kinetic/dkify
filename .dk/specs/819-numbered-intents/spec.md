# Feature specification: Numbered work intents

**Feature**: `819-numbered-intents`   **Branch**: `819-numbered-intents`   **Created**: 2026-10-21
**Input**: Nick requested a public-readiness cleanup plan, then numbered intents with descriptive names and in-file dates/version/metadata; implementation plans belong to specs.

## User scenarios

### US1 — Find and author briefs (P1)

Maintainers need a predictable home for work briefs, distinct from feature implementation plans.

**Independent test**: Follow the shipped template to create a numbered brief and pass it into the existing planning workflow.

**Acceptance scenarios**:
1. Given no intents, when the first is authored, then its ID is 001, its name is descriptive and its metadata includes title, document version, created/updated dates, status and owner.
2. Given existing or concurrent intents, when another is authored, then known branch IDs are checked and no document is overwritten; collisions are reconciled before merge.
3. Given a feature, when its implementation plan is authored, then its feature-local location is unchanged.

### US2 — Preserve verification and compatibility (P1)

Users adopting the convention need branch guards and task ownership to recognize it while older consumers keep working.

**Independent test**: Branch-gate and task-loop fixtures exercise canonical and legacy briefs, stale briefs and undeclared scratch files.

**Acceptance scenarios**:
1. Given an unrelated intent already on main, when a branch edits code without its own brief, then the guard blocks and names the new convention.
2. Given a numbered intent added on this branch, when code is edited, then it passes; README and malformed names do not count.
3. Given a legacy standalone plan, when its existing guard/task workflows run, then they retain compatibility.
4. Given a task declaring an intent, when verify commits, then that intent lands and undeclared scratch intents stay out.

### US3 — Review readiness work and retain old notes (P2)

Nick needs an actionable cleanup intent covering publication risks and folder organization, with existing notes preserved.

**Independent test**: Compare 16 migrated bodies to baseline; inspect the readiness intent for file dispositions, target tree, dependencies, proof and owner decisions.

**Acceptance scenarios**:
1. Given 16 notes, when migrated, then each has a numbered name, in-file metadata, unchanged body and recorded legacy path.
2. Given the dated audit, when the readiness intent is reviewed, then current-tree scrub, structure, packaging, history/artifacts, branches, CI and final visibility approval have explicit outcomes and verification.

### Edge cases

- IDs greater than 999 remain valid. Zero is not a valid intent number.
- Imported notes use `imported` rather than an unverified completion claim.
- Metadata and allocation are agent conventions; the guard checks names, not document fields.
- Planning must not initiate broader destructive cleanup or change repository visibility; the owner separately authorized working-artifact removal below.

## Requirements

- **FR-001**: New briefs MUST use numbered descriptive names in `.dk/intents/`, with dates and document version inside. *(US1)*
- **FR-002**: Guidance MUST distinguish intents from feature plans and document allocation, collision handling and planning input. *(US1)*
- **FR-003**: Branch guards MUST recognize canonical intents for current work while retaining legacy plans and bug reports. *(US2)*
- **FR-004**: Task commits MUST include declared intent work and exclude undeclared intents. *(US2)*
- **FR-005**: The repo's 16 notes MUST migrate with original bodies and path mapping. *(US3)*
- **FR-006**: A readiness intent MUST specify a clean target layout, dispositions, ordered workstreams, evidence and owner-controlled cutover. *(US3)*
- **FR-007**: Root `briefs/`, `_research/` and tracked local agent configuration MUST be removed from public source in this PR; local agent/editor/diagram outputs MUST be ignored, historical retrieval documented and required packaged agent templates retained. *(US3; owner follow-up)*

### Key entities

- Intent: stable numeric identity, descriptive title, revision, dates, status, owner and work brief.
- Feature plan: implementation design derived from a spec, separate from the originating intent.

## Success criteria

- **SC-001**: Template and guidance agree on one convention; feature planning remains unchanged.
- **SC-002**: Positive, negative and legacy branch/task fixtures pass without a core budget increase.
- **SC-003**: All 16 original bodies survive and a complete readiness intent exists; only separately authorized working-artifact removal occurs, with no broader cleanup or visibility change. Clean-checkout regeneration still works.

## Assumptions

- “Data” includes date and brief metadata; no database or new CLI is needed.
- Allocation is agent-side; compatibility preserves old consumer plans without creating new ones here.
- Audit facts are dated and must be rechecked before execution/cutover.

## Clarifications

- 2026-10-21: Numbered intents and feature-local plans requested explicitly (source: user). No blocking clarification.
- 2026-10-21: “you can delete the briefs/ folder wit this prr” authorizes removing its four tracked files in this PR (source: user). This does not authorize other cleanup or history deletion.
- 2026-10-21: Nick additionally requested excluding `_research/`, agent folders and Archify artifacts as scaffold-development artifacts (source: user). Remove tracked research/local renders and ignore local outputs; preserve packaged tool assets and historical Git records (source: implementation assumption).
