# Feature specification: <feature title>

**Feature**: `<NNN-short-name>`   **Branch**: `<branch>`   **Created**: <YYYY-MM-DD>
**Input**: <the brief, quoted or summarised in one paragraph>
<!-- With .dk/model/: cite each node this feature changes or relies on as [model: <area>/<name>], or write "no product change". -->

## User scenarios

<!-- Prioritised stories. Each is independently testable: shipping only P1 is a usable slice. -->

### US1 — <title> (P1)

<Who wants what, and why, in two or three sentences.>

**Why this priority**: <the value it delivers first>

**Independent test**: <how to prove this story alone works>

**Acceptance scenarios**:

1. **Given** <state>, **When** <action>, **Then** <observable outcome>
2. **Given** <state>, **When** <action>, **Then** <observable outcome>

### US2 — <title> (P2)

…

### Edge cases

- What happens when <boundary or failure>?

## Requirements

### Functional requirements

- **FR-001**: The system MUST <testable capability>. *(US1)*
- **FR-002**: Users MUST be able to <testable capability>. *(US1, US2)*

### Key entities

- **<Entity>**: <what it represents, key attributes, relationships — no storage details>

## Success criteria

- **SC-001**: <measurable, technology-agnostic outcome, e.g. "a new user completes sign-up in under 2 minutes">
- **SC-002**: <…>

## Assumptions

- <what was assumed instead of asked, and why it is a safe default>

## Clarifications

<!-- Filled by /dk-clarify. One `### Session YYYY-MM-DD` block per session:
- Q: <question> → A: <answer> (source: user | assumption) -->
