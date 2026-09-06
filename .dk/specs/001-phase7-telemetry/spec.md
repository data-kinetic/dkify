# Feature: phase7-telemetry

## Summary

Phase 7 completes dkify's telemetry story: every run becomes a **privacy-scrubbed**
trace payload that is exported durably and non-blockingly **under explicit consent**,
so teams can see cross-session, cross-agent run activity in their observability stack.
The same work fixes the upgrade on-ramp for repos with an existing `.dk/` directory
(dkify#26) and the goose result-channel gap (dkify#27), so real-world repos can adopt
current dkify — and goose autonomous phases can chain — without hand-copied backups or
empty-prompt failures.

**Source:** `.dk/plans/2026-09-02-phase-7-and-open-issues.md`

---

## User Scenarios & Testing

### US-1: Adopt an existing `.dk/` directory without a clean-room install (P1)

**As a** user with a repo that already has a `.dk/` directory (but no `config.yaml`),
**I want** `upgrade --adopt` to bring my project onto the current scaffold,
**so that** I do not need a hand-copied backup or a forced reinstall.

**Acceptance Scenarios:**

```gherkin
Given a repo whose .dk/ exists but has no config.yaml
When I run upgrade --adopt
Then either a minimal config + manifest are seeded, with no other writes
  or the command exits non-zero with a diagnosis naming the files it saw and the next command

Given a repo whose .dk/ has no config.yaml
When I seek help restoring context files
Then the documented restore operates only on the files that actually exist
And it does not fail the whole sequence when one listed file is absent
```

**Edge Cases:**
- `.dk/` contains only docs/memory content (a "pre-manifest" project), not a broken install.
- This state must **not** be routed to `init --force` — adopt/upgrade is the on-ramp for "there is already a `.dk/`"; force-init is a reinstall.
- The one-line "not found" error is not a diagnosis; the failure output must name files and the next command.

### US-2: Force-init over a foreign `.dk/` never silently replaces anything (P1)

**As a** user who wants a clean reinstall over a foreign `.dk/` directory,
**I want** `init --force` to list and back up every non-scaffold file before writing,
**so that** nothing is silently destroyed.

**Acceptance Scenarios:**

```gherkin
Given a foreign .dk/ containing non-scaffold files
When I run init --force
Then the non-scaffold files are listed and backed up (the .dk/.upgrade-backup/ contract)
And the command prints what will be overwritten before writing anything
And no non-scaffold file is replaced without a backup existing first
```

### US-3: `doctor` explains exactly what adopt can and cannot do (P1)

**As a** user running `dkify doctor`,
**I want** the `--adopt` suggestion to appear only when it will actually succeed,
**so that** I do not chase a dead-end recommendation.

**Acceptance Scenarios:**

```gherkin
Given a .dk/ directory with no config.yaml and no manifest
When doctor runs
Then it does not suggest upgrade --adopt unless config.yaml is present
And it distinguishes "pre-manifest dkify project" from ".dk/ is not a dkify project"
```

### US-4: Telemetry payloads never leak the repo (P1)

**As a** user considering telemetry on a private codebase,
**I want** the payload for any run to be guaranteed free of sensitive content,
**so that** enabling telemetry is safe.

**Acceptance Scenarios:**

```gherkin
Given a real run record containing a client path and a credential-shaped string
When the telemetry payload is projected
Then neither the path nor the credential appear anywhere in the payload
And no hostname, username, absolute path, transcript, diff, file content,
  gate tail, or reviewer text appears
And the git remote appears only as a hash of the remote
```

**Edge Cases:**
- The projection is validated by a whitelist test built from a **real** run record — never a passthrough dict.
- A goose run that never wrote `dk.result.v1` (`result_channel: "none"`/`"sentinel"`) still projects cleanly — see US-9.

### US-5: Preview the exact payload before enabling anything (P1)

**As a** user,
**I want** to see the exact telemetry payload a run would produce before I consent,
**so that** consent is informed.

**Acceptance Scenarios:**

```gherkin
Given a completed run and telemetry not yet enabled
When I run telemetry preview <run_id>
Then the exact payload renders offline, with no network access attempted
And it works before telemetry is enabled in any way
```

### US-6: Export never makes my commands wait on the network (P1)

**As a** user with telemetry enabled,
**I want** export to happen after my command finishes, in a detached process,
**so that** command latency and reliability are unaffected.

**Acceptance Scenarios:**

```gherkin
Given a command that produces a run, with telemetry enabled
When the command ends
Then the payload is written to the outbox and validated against the schema before any egress
And a detached flush process is spawned, not an in-process network call
And a hung endpoint delays the command by no more than the spawn itself

Given a flush that fails to deliver
When retries are exhausted
Then delivery was retried at 1m → 5m → 30m → 2h → 12h, eight attempts total
And the payload moves to the dead-letter area with a single log line
```

### US-7: Consent is explicit, and a hard off-switch exists (P1)

**As a** user,
**I want** telemetry to be opt-in with a typed confirmation and an environment kill switch,
**so that** nothing leaves my machine unless I explicitly said so.

**Acceptance Scenarios:**

```gherkin
Given telemetry not yet enabled
When I run telemetry enable without an org id set
Then it refuses
When I run telemetry enable with an org id set
Then it renders the exact payload from a real local run and requires typed confirmation

Given DK_TELEMETRY=0
When any command runs
Then nothing is sent, nothing is queued, and even the detached flush is suppressed

Given the OTLP tenancy partition (dk-alchemy#1597) is still open
When doctor runs
Then it states plainly why telemetry.otlp.enabled is false — no silent or unexplained state
```

**RESOLVED (T028, 2026-09-06)** — `doctor` **warns** (design as written, plan §7.3 / Phase 0): a DK045 warn-level finding when telemetry is on for a repo whose git remote is outside the known orgs. Flipping to **refuse** stays an open question — a one-line change in the DK045 finding if product overrules (D005).

### US-8: Traces reflect the runs that really happened (P1)

**As a** user reading a trace,
**I want** one span per gate, taken from the run's own gate results,
**so that** the trace reflects what actually ran rather than an invented event log.

**Acceptance Scenarios:**

```gherkin
Given a run whose ledger record contains gates but whose transcript has only run_start → run_end
When spans are projected
Then a dk.gate span exists for every gate in Run.gates

Given the telemetry documentation
When it describes the event→span mapping
Then it matches the vocabulary the core ledger actually emits (run_start | run_end | exception | timeout)
And it does not claim tool_call or gate_end events the ledger never emits
```

**RESOLVED (T028, 2026-09-06)** — accept **shallower core-ledger spans** (A-3, plan §7.2): `dk.gate` spans projected from `Run.gates`, never transcript hot-path enrichment — a thin true tree beats a rich invented one. Flipping to deeper spans stays an open question: it trades hot-path risk (NFR-002) for trace depth and needs a product call (D002).

### US-9: Goose runs chain in autonomous phases (P2)

**As a** user running autonomous phases with goose,
**I want** each goose phase to record its result through the same channel as other agents,
**so that** phases chain without empty-prompt failures.

**Acceptance Scenarios:**

```gherkin
Given a goose run that completes
When the integration runs
Then the agent is instructed to write dk.result.v1

Given any run recorded with result_channel "none" or "sentinel"
When telemetry projects it
Then it projects cleanly — no crash, no skip, no degradation
```

### US-10: Audit what was actually sent (P2)

**As a** user,
**I want** to re-render what was sent for any run from the local sent journal,
**so that** I can verify export without trusting the sink.

**Acceptance Scenarios:**

```gherkin
Given a run that was exported
When I run telemetry audit <run_id>
Then the payload is re-rendered deterministically from the projection
And it matches what is recorded in .dk/telemetry/sent.jsonl
```

---

## Requirements

### Functional Requirements

- **FR-001** (US-1): `upgrade --adopt` on a `.dk/` with no `config.yaml` either seeds a minimal config + manifest with no other writes, or exits non-zero with a diagnosis that names the files it saw and the next command.
- **FR-002** (US-2): `init --force` over a foreign `.dk/` lists all non-scaffold files, backs them up (`.dk/.upgrade-backup/` contract), and prints what will be overwritten before writing.
- **FR-003** (US-3): `doctor` never suggests `upgrade --adopt` when the manifest is absent unless `config.yaml` is present, and distinguishes "pre-manifest dkify project" from "`.dk/` is not a dkify project".
- **FR-004** (US-1): The documented context-file restore path operates only on the files that exist and does not fail the sequence when one listed file is absent.
- **FR-005** (US-4): The telemetry payload for any run contains only whitelisted fields: no hostname, username, absolute path, transcript, diff, file content, gate tail, or reviewer text; a credential-shaped string never appears; the git remote appears only as a hash of the remote.
- **FR-006** (US-9): A run recorded with `result_channel` `"none"` or `"sentinel"` projects cleanly — no crash, no skip.
- **FR-007** (US-8): `dk.gate` spans are projected from `Run.gates` (`GateResult`), not from transcript events; a run whose transcript has only `run_start`/`run_end` still yields its gate spans.
- **FR-008** (US-5): `telemetry preview <run_id>` renders the exact payload offline with no network, and works before telemetry is enabled.
- **FR-009** (US-6): Exported payloads are written to the outbox at `.dk/telemetry/outbox/`, validated against `schemas/dk.run.v1.json` before leaving the machine, retried at 1m → 5m → 30m → 2h → 12h, eight attempts total, then moved to `outbox/dead/` with one log line.
- **FR-010** (US-6): Export happens out-of-process — at command end a detached flush is spawned; a hung endpoint delays a command by no more than the spawn.
- **FR-011** (US-7): Telemetry is enabled only when three keys are all present (`telemetry.enabled`, `telemetry.org_id`, per-sink `enabled`); `enable` renders the exact payload from a real local run and requires typed confirmation; it refuses when `org_id` is unset.
- **FR-012** (US-7): `DK_TELEMETRY=0` suppresses everything, including the detached flush.
- **FR-013** (US-7): The `telemetry:` config block has a documented default, and the doctor check (beside `DK027`) explains plainly why `telemetry.otlp.enabled` is `false` while the tenancy partition (dk-alchemy#1597) is open.
- **FR-014** (US-10): `telemetry audit <run_id>` re-renders the payload deterministically from the projection against `.dk/telemetry/sent.jsonl`.
- **FR-015** (US-7): Telemetry credentials live in the existing credentials store outside the project directory (a second store, never inside `.dk/`).
- **FR-016** (US-9): The goose integration instructs the agent to write `dk.result.v1` so autonomous phases chain.
- **FR-017** (US-6): The harness-runs delivery path is enabled only once the live API route exists — verified by a probe showing `POST /orgs/:orgId/harness/runs` as 401 (exists), never 404 — so nothing is built against a sink that is not there.

### Non-Functional Requirements

- **NFR-001** (US-6): Telemetry projection and preview are network-free and deterministic — the same run always produces the same payload.
- **NFR-002** (US-6): A hung or misbehaving telemetry endpoint can never delay, fail, or alter the outcome of any dkify command.
- **NFR-003** (US-4, US-5): Enabling telemetry is fully reversible and auditable from the local machine (sent journal + audit).

### Key Entities

| Entity | Description | Key Attributes |
|--------|-------------|----------------|
| Run | One dkify invocation, start to finish — the input to every projection | `run_id`, `command`, `kind`, `outcome`, `gates`, `result_channel`, `started_at/ended_at` |
| GateResult | One verification gate executed during a run | `name`, `command`, `exit_code`, `elapsed_ms`, passed |
| TokenUsage | Token consumption of a run | `prompt`, `completion`, `thinking`, `total` |
| Telemetry Payload | The privacy-scrubbed outbound representation of a run (`dk.run.v1`) | schema-validated, whitelisted fields, `remote_hash` |
| Span Record | One projected span in a trace | root run span, per-gate spans |
| Outbox | Local durable queue of payloads awaiting delivery | `.dk/telemetry/outbox/`, `dead/`, per-attempt backoff |
| Sent Journal | Append-only record of what left the machine | `.dk/telemetry/sent.jsonl` |
| Consent Configuration | The three-key gate that turns telemetry on | `telemetry.enabled`, `telemetry.org_id`, per-sink `enabled` |

---

## Success Criteria

- **SC-001** (US-1): A repo shaped like `no-hype-ai/rocksteady` (docs-only `.dk/`, `CLAUDE.md` at root, `AGENTS.md` only under `workspace/`) reaches the current scaffold via `upgrade --adopt` with no hand-copied backup and no failed restore step.
- **SC-002** (US-2): No `init --force` over a foreign `.dk/` can overwrite or delete a non-scaffold file unless a backup of that file already exists.
- **SC-003** (US-3): `doctor`'s adopt guidance is correct for both "pre-manifest project" and "not a dkify project" `.dk/` shapes (test-asserted).
- **SC-004** (US-4): The whitelist test, built from a real run record containing a client path and a credential-shaped string, passes in CI: neither appears in the payload.
- **SC-005** (US-8): A core-ledger run whose transcript is only `run_start` → `run_end` still yields a `dk.gate` span for every entry in `Run.gates` (fixture-tested).
- **SC-006** (US-5): `telemetry preview <run_id>` produces the exact payload with zero network access (asserted offline test).
- **SC-007** (US-6): A hung telemetry endpoint adds no more than one process-spawn duration to any dkify command (asserted test).
- **SC-008** (US-6): Every payload that leaves the machine validates against `schemas/dk.run.v1.json`; an invalid payload never egresses (asserted test).
- **SC-009** (US-7): `DK_TELEMETRY=0` produces zero telemetry side effects — no outbox writes, no flush spawn (asserted test).
- **SC-010** (US-9): Runs with `result_channel` `"none"`/`"sentinel"` project cleanly — no crash, no skip, no degradation (asserted test).
- **SC-011** (US-10): `telemetry audit <run_id>` reproduces exactly what `sent.jsonl` recorded for that run.
- **SC-012** (US-6, FR-017): `events.py` merges only after a live probe shows the harness-runs route exists (401, not 404); before that no harness events are emitted.
- **SC-013** (US-8): The documented event→span mapping matches the core ledger's actual vocabulary — no `tool_call`/`gate_end` claims.

---

## Assumptions

- **A-1**: dk-alchemy#1597 (OTLP tenancy partition) remains open; `telemetry.otlp.enabled` therefore stays `false`, and shipping OTLP traffic is out of scope for this feature until it lands.
- **A-2**: The Carbon `HarnessRun` route (model + routes, RLS) is delivered by the separate carbon monorepo plan; this feature's events delivery is gated on the live 401-not-404 probe (FR-017) and is not built against a non-existent sink.
- **A-3**: Shallower core-ledger spans are accepted (plan §7.2 recommendation) rather than enriching the transcript hot path — resolved in the US-8 clarification note (D002).
- **A-4**: Telemetry credentials live in the existing credentials store outside the project directory; a single shared OTLP credential remains until #1597 rolls out per-tenant credentials.
- **A-5**: Every run is a `dk.run.v1` ledger record regardless of which agent runtime produced it; telemetry must handle every result channel (`file | sentinel | artifacts | none`).
- **A-6**: "Foreign `.dk/`" means a directory with non-scaffold content that did not originate from the current scaffold; adopt/upgrade is the on-ramp, `init --force` is a reinstall.
- **A-7**: Feature numbering follows the project config (`branch_numbering: sequential`).
- **A-8**: Verification requiring live credentials (`~/.dk/credentials.json` / `DK_API_TOKEN`) is an environment prerequisite, not satisfiable in an unauthenticated review — recorded in the checklist.

---

## Clarifications

*Populated by `/dk.clarify` sessions.*

Open items carried from the source plan — **all resolved (T028, 2026-09-06)**:

1. **RESOLVED → D005** — doctor **warns** (does not refuse) when telemetry is on for a repo whose remote is outside known orgs (US-7, plan §7.3 / Phase 0). Design as written; the new DK045 finding also states plainly why `telemetry.otlp.enabled` stays off until dk-alchemy#1597. Open question: flipping to **refuse** is a one-line change in the DK045 finding if product overrules — nobody has been asked.
2. **RESOLVED → D002** — **shallower core-ledger spans** accepted (US-8, plan §7.2, A-3): `dk.gate` from `Run.gates`, never the transcript hot path. Open question: flipping to deeper spans (enriching the transcript) remains possible but trades hot-path risk (NFR-002) for trace depth — needs a product call.