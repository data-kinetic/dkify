> **PARKED 2026-09-22 — do not implement from this file as written.**
>
> **What this is:** the spec for flipping dkify's telemetry on (dkify#42), written on
> branch `feature/002-telemetry-flip-on`. That branch has 34 commits and was last touched
> 2026-09-07. It forked from `d0e773a` that same day, and by 2026-09-22 it was 173 commits
> behind `main`. 20 of its tasks are ticked and 10 are open (T021–T030, deferred on gate G2).
>
> **Why parked, not merged:** the code has moved too far to salvage or rebase. Since the fork:
> - 009 replaced the flat `config.py` with a typed registry.
> - 009's D026 decided where each record type is stored.
> - 010 and 011 reshaped the executor and attribution.
> - `.dk/plans/2026-09-20-telemetry-storage-authority.md` found that this branch *disagrees
>   with main about who owns a record*, which is a bigger problem than being stale. A rebase
>   would settle that by whoever resolved the conflict. 009's D026 has since decided that
>   question, so a revival starts from D026, not from this branch.
>
> A rebase would mean rewriting most of the branch against interfaces it has never seen.
>
> **Why kept:** the *plan* still holds value. That means the flip gates and who owns each one
> (`contracts/flip-gates.md`), the probe journal, the acceptance scenarios, and the blockers.
> #42 and #13 are still open, and they're blocked on the same external deliverable
> (dk-alchemy#1597).
>
> **To pick it back up:**
> 1. Start a fresh feature from `main`, numbered after the current highest (`002` is now
>    `002-conductor-finalization`).
> 2. Re-derive the plan against 009's config registry and D026.
> 3. Use this directory as the research input.
>
> The original code is preserved unchanged at
> `origin/parked/002-telemetry-flip-on` (`a3b96ac`). This copy lives under
> `.dk/plans/parked/` on purpose. Under `.dk/specs/`, the store would ingest its open tasks as
> live work, and its `002` prefix would collide with an existing feature.

# Feature: telemetry-flip-on

## Summary

dkify's phase-7 telemetry exporter is shipped and verified but **deliberately inert**: no
telemetry egresses until (a) the production sink's harness route is proven live, (b)
per-org ingest tenancy makes credentials per-org-safe, and (c) real credentials exist.
This feature completes the remaining dkify#42 flip-on work: wire harness delivery once the
sink route is live, flip OTLP consent on by default under safe tenancy, prove live
acceptance in the production observability stack under exactly the right tenant, and close
out every "gated" caveat so telemetry is documented as shipped-and-live.

Every flip gate sits on an external deliverable owned by another repo. This spec names each
gate, its owner, and the acceptance that proves it open — so a reviewer can tell at a glance
whether a flip is genuinely unblocked, and no step can pass on a guess.

**Source:** `docs/telemetry-rollout-coordination.md` (single source of truth, kept current
against the DK mesh and live probes).

---

## User Scenarios & Testing

### US-1: Harness telemetry flows the moment the sink route is live (P1)

**As a** dkify user, **I want** run-harness events to start delivering to the production
sink as soon as the sink actually answers, **so that** my trace telemetry is complete
without rework after the platform lands.

**Acceptance Scenarios:**

```gherkin
Given the sink's harness route answers 404 to an unauthenticated probe
When a run completes with pending harness events
Then those events remain deferred and no delivery is attempted

Given the sink's harness route answers 401 to an unauthenticated probe (live-verified)
When the next flush cycle runs
Then pending harness events are delivered
And the delivery is recorded in the sent journal with its payload hash
And the audit re-render reproduces that record
```

**Edge Cases:**
- The route regresses from 401 back to 404 — events resume deferral without error or loss.
- A delivery the sink already acknowledged returns "already delivered" — treated as
  delivered, never re-sent in a way that creates a duplicate sink record.
- A delivery attempt fails after the gate passed — retried on the existing backoff schedule,
  not dropped.

### US-2: OTLP consent flips on by default, safely (P1)

**As a** dkify org, **I want** trace export enabled by default once the sink can isolate my
tenant, **so that** new installs get observability without an extra opt-in — and existing
installs never lose what they already chose.

**Acceptance Scenarios:**

```gherkin
Given per-org ingest tenancy is live at the sink and the credential story is per-org-safe
When a new project is configured
Then OTLP export is enabled by default
And no export occurs before explicit consent and an org identifier exist

Given per-org ingest tenancy is live at the sink
When an existing project that already enabled telemetry upgrades
Then its consent and export settings carry over unchanged
And no telemetry is lost or duplicated by the migration
```

**Edge Cases:**
- Existing projects with export explicitly disabled stay disabled.
- A user with consent but no org identifier is blocked at enable time — never silently
  exported to a shared tenant.
- `DK_TELEMETRY=0` continues to suppress everything after the flip.

### US-3: Live acceptance — one real trace, under exactly one tenant (P1)

**As a** dkify maintainer, **I want** to prove one real local run's trace lands in the
production observability stack under the target tenant and no other, **so that** the
flip-on is verified end-to-end rather than only unit-tested.

**Acceptance Scenarios:**

```gherkin
Given real credentials exist for a known org
And a real local run completes with telemetry enabled
When flushing and ingestion complete
Then the run's trace is visible under that org's tenant
And no other tenant can see it

Given no credentials exist or can be obtained
When the live-acceptance step runs
Then the step reports the external blocker that prevents it
And does not pass, and does not silently skip
```

**Edge Cases:**
- Trace missing after a green flush — investigated as a defect, never forced through.
- Credentials exist but the sink tenant partition is not yet provisioned — same blocked
  reporting, different named blocker.

### US-4: Close-out — docs, doctor, and the record tell the truth (P2)

**As a** dkify user, **I want** docs and diagnostics to stop saying telemetry is "gated",
**so that** I can trust what I read and act on current behavior.

**Acceptance Scenarios:**

```gherkin
Given all flip-on items are complete
When I read the telemetry docs, the OTLP span contract, and run doctor
Then no "gated on" caveat remains in any of them
And doctor's telemetry check describes the live state
And a decision record captures the flip-on and its rationale
And the follow-up issue tracking the flip-on is closed
```

### US-5: Nothing egresses until its gate is proven (P2)

**As a** dkify user, **I want** telemetry to stay inert while any required gate is
unproven, **so that** no private run data ever leaves my machine on a guess.

**Acceptance Scenarios:**

```gherkin
Given any required gate is unproven — route 404, no per-org tenancy, or no credentials
When a run completes with telemetry configured
Then no telemetry egresses
And the reason for deferral is observable in config, probe records, or diagnostics
```

**Edge Cases:**
- Two of three gates proven but one missing — nothing egresses (all gates are required).
- A gate flips open mid-run — the run's telemetry behaves per the gate state at flush time,
  and the deferral reason is recorded for either outcome.

---

## Requirements

### Functional Requirements

- **FR-001**: Harness delivery activates only when a live probe of the sink's harness route
  returns 401, not 404; the probe result is recorded with the run that consumed it.
  (US-1, US-5)
- **FR-002**: Once activated, pending harness events are delivered on the normal retry path
  and recorded in the append-only sent journal with the payload hash. (US-1)
- **FR-003**: An "already delivered" sink response counts as delivered and never creates a
  duplicate sink record. (US-1)
- **FR-004**: If the route regresses to 404, harness events resume deferral without error or
  data loss. (US-1, US-5)
- **FR-005**: The OTLP export default flips to enabled only after per-org ingest tenancy
  exists and the credential story is per-org-safe. (US-2, US-5)
- **FR-006**: The flip ships a migration for existing projects: consent and per-project
  export state survive with no loss, no duplication, and no unsolicited exports. (US-2)
- **FR-007**: Exports never begin before explicit consent and an org identifier exist for
  the user — the three-key consent gate from phase 7 is preserved. (US-2, US-5)
- **FR-008**: Live acceptance requires real credentials for a known org; without them, the
  step reports the external blocker that prevents it rather than passing or silently
  skipping. (US-3)
- **FR-009**: Tenant isolation is proven by inspection: the acceptance trace is visible
  under exactly the target tenant. (US-3)
- **FR-010**: Close-out: no "gated on" caveat remains in the telemetry docs or the OTLP span
  contract; doctor's telemetry check describes live state; a decision record is saved; and
  the flip-on tracking issue is closed. (US-4)
- **FR-011**: Each flip-on step names the external deliverable it sits on — owner repo,
  issue identifier, and live-verified state — so a reviewer can confirm the gate is
  genuinely open at review time. (US-1, US-2, US-3, US-5)

### Key Entities

| Entity | Description | Key Attributes |
|---|---|---|
| External gate | A deliverable outside dkify that a flip-on step waits on | Owner repo, issue id, live-verified state, step it blocks |
| Sink harness route | The production ingestion endpoint for harness runs; availability is the gate for harness delivery | Answers 401 when live, 404 when not |
| Ingest tenancy | The sink's per-org partition and per-org-credential safety at the OTLP edge | Per-org partitioned, credential-safe |
| Credentials bundle | Real org credentials required for live acceptance | Clerk profile + OTLP namespace present |
| Sent journal | Append-only record of delivered telemetry | Payload hash, timestamp, audit re-renderable |
| Telemetry defaults | Shipped configuration values that change at flip-on | OTLP enabled flag, consent keys, org id |
| Coordination map | The dependency/ownership record for all remaining flip-on work | Gate, owner repo, issue, live state, verify date |

## Success Criteria

- **SC-001**: The harness route probe returns 401 on three consecutive checks, and pending
  harness events then appear in the sent journal for a real run within one retry cycle.
  (US-1)
- **SC-002**: After the default flips, every existing project that had telemetry enabled
  still has it enabled with consent intact — zero consents lost, zero duplicate sink
  records. (US-2)
- **SC-003**: One real local run's trace is visible in Grafana under the target tenant and
  no other; a second tenant cannot see it. (US-3)
- **SC-004**: Zero telemetry egresses while any gate is unproven — asserted across three
  cases: route 404, no tenancy, no credentials. (US-5)
- **SC-005**: A search of the telemetry docs, the OTLP span contract, and doctor output
  finds no "gated on" caveat; the decision is recorded; the tracking issue is closed.
  (US-4)
- **SC-006**: The coordination map is refreshed — every gate re-verified within 7 days of
  the previous verification, per the mesh stale policy. (US-1, US-2, US-3)

## Assumptions

- The tracked external deliverables land as planned: the harness route answers 401
  (monorepo#69), per-org ingest tenancy lands (dk-alchemy#1705), and credentials become
  obtainable (monorepo#65).
- The D-MT-01 reconciliation may prove the trace path needs less than a full tenancy
  partition — but the default flip (FR-005) still waits for per-org-credential safety.
- A human with a browser can complete any provisioning the product API cannot do
  machine-to-machine (M2M auth is not yet available).
- Phase-7 behavior — `DK_TELEMETRY=0` suppresses everything, including detached flush —
  continues to hold after the flip and is carried over without re-testing as new behavior.
- "Live acceptance" evidence may be collected incrementally as each gate opens; SC-003 is
  the final, complete proof.

## Clarifications

- `[NEEDS CLARIFICATION]` If D-MT-01 holds, should dkify adopt sender-side tenancy ("org on
  spans", no platform change) instead of waiting on a full per-org partition at the sink?
  This changes the span contract and the FR-005 gate. (Security + contract scope.)
- `[NEEDS CLARIFICATION]` Does "live acceptance" require an end-to-end trace through the
  harness route, or is a CLI-run trace via the OTLP edge sufficient for item 3? (Scope of
  SC-003.)

*Populated by `/dk.clarify` sessions.*