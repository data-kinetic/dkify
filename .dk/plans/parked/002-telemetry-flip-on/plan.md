> **PARKED 2026-09-22 — see the banner at the top of [`spec.md`](spec.md).** Historical;
> these tasks are not live work, and the code they describe is not on `main`.

# Implementation Plan — telemetry-flip-on (dkify#42)

**Branch**: `feature/002-telemetry-flip-on`
**Date**: 2026-09-07
**Spec**: [spec.md](spec.md) · **Research**: [research.md](research.md) ·
**Data model**: [data-model.md](data-model.md) ·
**Contracts**: [flip-gates.md](contracts/flip-gates.md) ·
[probes-journal.md](contracts/probes-journal.md) ·
**Source of truth for gate state**: `docs/telemetry-rollout-coordination.md`

## Summary

**Primary requirement**: complete the dkify#42 flip-on — wire harness delivery
once the sink route answers 401, flip OTLP consent on by default once ingest
tenancy is per-org-safe, prove live acceptance under exactly one tenant, and
close out every "gated" caveat — while **nothing egresses until its gate is
proven** (US-5).

**Technical approach**: three gates, three honest mechanisms (research R3) — G1
the harness route is verified by the shipped runtime probe, now made observable
by a new append-only probe journal (`probes.jsonl`); G2 per-org tenancy is
verified by the recorded acceptance of dk-alchemy#1705 and landed as a single
reviewed flip commit (default block + `enable` + doctor + docs), no runtime
tenancy machinery; G3 credentials are checked at acceptance time by a new
`dkify telemetry verify-live` step that reports the named blocker instead of
passing or skipping. The flip changes configuration and consent, never the
phase-7 exporter, outbox, or journal — zero data migration, zero re-send
(FR-006).

## Technical Context

| Dimension | Value |
|-----------|-------|
| Language/Version | Python ≥ 3.11 (CI matrix 3.11/3.13/3.14; this machine dogfoods 3.12.14 via `.dk/.venv`) |
| Primary Dependencies | **none new** — stdlib only (`urllib`, `json`, `pathlib`), same as phase 7; validation hand-rolled (`probes.py` mirroring `validate.py`), `jsonschema` stays dev-only |
| Storage | `.dk/telemetry/probes.jsonl` (new, gitignored, append-only) joins the machine-local telemetry dir; config defaults in `dkify/config.py`; no migration of outbox/journal |
| Testing Framework | pytest ≥8 (CliRunner black-box; the shipped `transport` / `harness_probe` seams stub every network touch; `live` marker for the acceptance suite) |
| Target Platform | macOS/Linux CLI; CI ubuntu-latest |
| Project Type | Python CLI (Typer) — flip is configuration + consent + diagnostics, not a new service |
| Performance Goals | Egress never on a command's critical path (unchanged); probes stay off the command path inside the detached flush; probe journal write O(1) append |
| Constraints | Three-key consent + `DK_TELEMETRY=0` unchanged (FR-007); merge-not-clobber config backfill (FR-006); no telemetry egress while any gate unproven (SC-004); each step names owner repo + issue + live state (FR-011); no silent skip (FR-008) |
| Scale/Scope | 3 external gates, 4 dkify#42 items; ~4 new/modified modules, ~1 new command, 1 new script surface, docs close-out; no exporter behavior change |

## Constitution Check

No `.dk/memory/constitution.md` exists; the standing bar is
`.dk/memory/principles.md` — **simple, complete, senior** — and this plan holds:
plan-before-code (this document), no speculative code (nothing built against an
unproven gate — G2 flip is a reviewed commit, G1 uses the shipped probe, G3
reports blockers), no unnecessary dependencies (zero new deps), verify-before-
done (every milestone ends at green gates; live acceptance is an explicit step).

## Verified Baseline (2026-09-07)

- Telemetry suite: **153 passed** locally (`.dk/.venv` Python 3.12.14); phase-7
  suite per coordination doc: 1565 passed, 11 skipped.
- G1 probe: `POST /orgs/:orgId/harness/runs` with bogus bearer + `{}` → **404**
  — gate closed, `events.py` inert.
- `api.datakinetic.com/health` → **200** (reachable).
- G3: no `~/.dk/credentials.json`, no `DK_API_TOKEN`, and none obtainable
  (monorepo#65 — no M2M auth).
- G2: no per-org partition at the OTLP edge (dk-alchemy#1705 open; #1597 open).
- Driver code exists (`events.py`, `flush.py`, consent, exporter,
  journal, validate, auth, CLI) — the flip's only new runtime surface is the
  probe journal, the verify-live step, and the flip commit's config/doctor/docs.

## Gate table (FR-011 — reviewer's at-a-glance check)

| dkify#42 step | Gate | Owner · issue | Live-verified state (2026-09-07) | Mechanism (R3) |
|---|---|---|---|---|
| 1 wire harness | G1 route 401-not-404 | monorepo · monorepo#69 | **404 — closed** | runtime probe + probes.jsonl |
| 2 flip OTLP default | G2 per-org tenancy | dk-alchemy · #1705 (#1597 bg) | **no partition — closed** | recorded acceptance → flip commit (M3) |
| 3 live acceptance | G3 credentials | monorepo · monorepo#65 | **none obtainable — closed** | runtime credential check (M2) |

## Project Structure

```
src/dkify/
├── telemetry/
│   ├── probes.py        # NEW  — dk.probe.v1 journal: record()/recent()/last_status(),
│   │                          append-only, hand-rolled validation (M0)
│   ├── events.py        # EDIT — probe_harness_runs/harness_ready record each probe
│   │                          via a recorder seam (FR-001); gate logic unchanged
│   ├── flush.py         # EDIT — the harness-events pass records its probe + the
│   │                          delivered/deferred counts of the pass that consumed it
│   ├── cli.py           # EDIT — status renders gate state (last probe, defaults,
│   │                          credential presence); enable consents otlp post-flip (M3);
│   │                          NEW verify-live command (M2)
│   ├── verify_live.py   # NEW  — the live-acceptance step: preflight(G3) → run →
│   │                          flush → tenancy check; BLOCKED reporting, no silent skip
│   └── consent.py       # (unchanged — three-key gate + kill switch preserved)
├── config.py            # EDIT — default_telemetry_block(): otlp.enabled → true (M3, gated)
├── doctor.py            # EDIT — DK045 describes live state post-flip; pre-flip keeps the
│                          explanation; refers to gate state via probes.last_status (M0/M3)
tests/
├── test_telemetry_probes.py       # NEW  — append-only, [NOLOG], [ZVAL], determinism (M0)
├── test_telemetry_events.py       # EDIT — 401→ready, 404→defer, network-error→close (exists)
├── test_telemetry_exporter.py     # EDIT — 409 no-duplicate, 404-regression mid-flight,
│                                  #        gate-flip mid-run, SC-004 no-egress triple (M1)
├── test_telemetry_consent.py      # EDIT — migration: explicit-false stays, enabled carries,
│                                  #        DK_TELEMETRY=0 wins, org_id required (M3)
├── test_telemetry_cli.py          # EDIT — status gate readout; enable both-sinks post-flip;
│                                  #        verify-live blocked path (M2/M3)
├── test_doctor.py                 # EDIT — DK045 live-state text; no "gated on" (M4)
└── test_telemetry_verify_live.py  # NEW  — live-marked end-to-end + blocker paths (M2)
scripts/
└── telemetry-live-acceptance.sh   # NEW  — thin wrapper over verify-live for the runbook (M2)
docs/
├── telemetry.md                   # EDIT — drop "gated"/"off by default until…" prose (M4)
└── telemetry-rollout-coordination.md  # EDIT — gate rows verified ≤7d; flip recorded (M4)
.dk/specs/001-phase7-telemetry/contracts/otlp-spans.md  # EDIT — drop "gated on #1597" (M4)
```

## Phase 0 — Research

Full decisions in [research.md](research.md). Summary:

- **R1 — D-MT-01 reconciliation**: span contract stays org-free; tenancy stays
  credential-scoped; FR-005 gate stays on dk-alchemy#1705 per-org credential
  safety. Sender-side org attributes cannot isolate tenants while a shared
  credential exists (the #1597 hazard).
- **R2 — Live-acceptance scope**: SC-003 is a CLI trace via the OTLP edge;
  harness-route e2e is separately proven by sent-journal appearance (SC-001).
  Tenancy proof is not blocked on the harness route.
- **R3 — Gate verification**: G1 runtime probe + probes.jsonl; G2 recorded
  acceptance + reviewed flip commit; G3 runtime credential check with blocked
  reporting. No runtime tenancy constant, no machine-readable gate cache.
- **R4 — Flip mechanics**: flip = default block + `enable` + doctor + docs in
  one commit; merge-not-clobber = no migration, zero consent loss, zero re-send.
- **R5 — No new deps**: stdlib probe journal, hand-rolled validation, pytest
  seams, `live` marker.

## Phase 1 — Design (artifacts in this directory)

- **`data-model.md`** — ExternalGate, ProbeRecord (`dk.probe.v1`), IngestTenancy,
  CredentialsBundle, TelemetryDefaults, CoordinationMap; the flip state machine
  (Inert → Harness-live / Gated-flip → Live).
- **`contracts/flip-gates.md`** — the three gates, verification protocol,
  live-acceptance procedure, stale policy (7 d), non-goals.
- **`contracts/probes-journal.md`** — `probes.jsonl` record shape, validation,
  read APIs, tests.
- **`quickstart.md`** — gate re-probing, local stubs, verify-live, when to flip.

## Milestones & Tasks

### M0 — Probe journal + gate readout (unblocked; lands first)

Makes deferral observable (FR-001, US-5) and gives `status`/doctor a gate
readout.

1. `probes.py` — `record()`, `recent()`, `last_status()`, `validate_record()`;
   append-with-flush atomic-rename pattern from `journal.py`.
2. `events.py` — `probe_harness_runs`/`harness_ready` accept a recorder seam;
   every probe appends a record (status, ready, endpoint, org_id).
3. `flush.py` — the harness-events pass records its probe with the pass scope
   and delivered/deferred counts (the *run that consumed it*).
4. `cli.status` — render gate state: last probe (status/ts), defaults, and
   credential presence (no egress, local reads only).
5. `doctor.py` DK045 — pre-flip explanation gains the probe observation
   ("route answered 404 at <ts> — harness deferred").
6. Tests: `test_telemetry_probes.py` (append-only `[IMMUT]`, `[NOLOG]`
   credential-shaped fixture, `[ZVAL]` mutated record rejected, determinism);
   extend events/flush tests for the recorder seam.

**Exit gate**: full telemetry suite green; `status` shows a real probe record
after a flush against the live 404 route; a handwritten bad line fails
validation.

### M1 — Flip-wiring regression proofs (unblocked; proves FR-001..004, SC-004)

The code is probe-gated already; this milestone pins the flip behavior with
tests so the flip needs no rework (US-1).

1. 401 (stubbed, 3 consecutive — SC-001) → harness events deliver, recorded in
   `sent.jsonl` with payload hash; probes.jsonl records each probe.
2. 409 already-delivered → treated as delivered, no duplicate sink record
   (`[IDMPT]`, FR-003).
3. Route regresses to 404 mid-flight → next pass defers again, no error, no
   loss, nothing already journaled re-sent (FR-004).
4. Gate flips open mid-run → behavior follows the gate state at flush time, and
   the deferral/delivery is recorded for either outcome (US-5 edge).
5. SC-004 no-egress triple: route 404 / no tenancy (pre-flip default) / no
   credentials (verify-live preflight) — zero egress asserted in each.

**Exit gate**: the five test groups green against stubbed seams; SC-004 triple
explicitly named (searchable).

### M2 — Live-acceptance harness (unblocked; blocked path is live today)

1. `verify_live.py` + `dkify telemetry verify-live`: preflight (G3 credential
   check, consent) → run one real local run (any command writing `run.json`,
   `run_id` noted) → flush (payload hash in `sent.jsonl`) → tenancy check
   (trace visible under target tenant, absent under a second) with capped poll.
2. Outcome contract: `PASS` (evidence: trace id, tenant, timestamps) · `BLOCKED`
   (named external blocker: monorepo#65 / dk-alchemy#1705 / G1) with distinct
   non-zero exit · a green flush with a missing trace is a **defect**, never
   forced through (US-3 edge).
3. `scripts/telemetry-live-acceptance.sh` — thin runbook wrapper.
4. `test_telemetry_verify_live.py` — `live`-marked e2e (skipped without
   credentials) plus cli-tested blocked paths (no creds → blocked-message +
   exit ≠ 0, no silent skip; kill-switched → blocked).

**Exit gate**: blocked path exercises end-to-end with zero network; live path
documented and runnable by a human with provisioned credentials.

### M3 — OTLP default flip (GATED on G2: dk-alchemy#1705 acceptance → decision D013)

1. `config.default_telemetry_block()` — `otlp.enabled: true` (default flip,
   FR-005); nothing else in the block changes.
2. `cli.enable` — consents **both** sinks (otlp + events), keeping the typed
   org-id confirmation and the refuse-unset-org behavior (FR-007).
3. `doctor.py` DK045 — replace the "off by design / #1597" info finding with
   live-state description; keep the out-of-org warn and the gate/deferral
   report (FR-010).
4. Migration tests (FR-006): existing project with explicit `otlp.enabled:
   false` stays off; enabled project's consent carries over unchanged; neither
   produces a duplicate sink record; `DK_TELEMETRY=0` still suppresses
   everything.
5. Record decision **D013** (`decisions.md`) naming #1705's acceptance, the
   D-MT-01 reconciliation (R1), and the verify date; coordination map row →
   `verified`.

**Merge rule (FR-011)**: this milestone's commit lands only when D013 is
recorded against a live-verified #1705 acceptance and reviewers can confirm the
state at review time. Until then the change set stays on the branch.

**Exit gate**: flip tests green; `enable` on a scratch project writes both
sinks; doctor output contains no "gated on" phrasing.

### M4 — Close-out (GATED on M3 + SC-001/SC-003 evidence)

1. `docs/telemetry.md` — rewrite the "why it is not on" section for the live
   state; no "gated" caveat remains (SC-005).
2. `.dk/specs/001-phase7-telemetry/contracts/otlp-spans.md` — drop the
   "gated on dk-alchemy#1597" lines (28–29); describe the live transport.
3. `doctor` output searched for "gated on" → empty (test, SC-005).
4. Coordination map refreshed: every gate row re-verified within 7 days
   (SC-006); `dkify mesh check` clean.
5. Tracking issues closed: dkify#42 (the flip-on); coordination doc also names
   dkify#13 — confirm which is still open at close-out and close both per the
   doc's close-out item.

**Exit gate**: grep `docs/telemetry.md`, `otlp-spans.md`, `telemetry status`,
and `doctor` for `gated on` → zero hits; SC-001/SC-003 evidence attached to the
close-out commit.

## Testing Strategy

- **Unit** (stubbed seams, no network): probe journal (M0), events gate matrix
  (404/401/network-error/regression), flush outcomes (delivered/deferred/409),
  migration and consent surface (M3).
- **Integration** (CliRunner): `status` gate readout; `enable` both-sinks;
  `verify-live` blocked paths; doctor DK045 text (M4 grep test).
- **Live** (`live` marker, CI-gated): the verify-live e2e runs with real
  credentials under exactly one tenant; SC-003 assertions. Skipped — visibly,
  not silently — when credentials are absent.
- **Dual validation**: `probes.validate_record` hand-rolled checker is checked
  against `jsonschema` in dev tests, the `validate.py` precedent.
- **Contract drift**: no new `schemas/` file (R5) — `dk.probe.v1` is pinned by
  contract doc + tests, like the sent journal.

## Deployment Approach

- No infrastructure: dkify is a released CLI. M0–M2 ship in the next release
  (M2's blocked path is live immediately). M3 is held on the branch until G2's
  acceptance is recorded (decision D013), then ships as a normal reviewed
  release — installs that upgrade simply get the new default; merge-not-clobber
  preserves every existing project's choice.
- Live acceptance runs in CI under the `live` marker once credentials exist
  (manual runbook until provisioning — monorepo#65), and the coordination map
  is refreshed within 7 days of each verification (SC-006).

## Complexity Tracking

| Area | Violation | Justification | Approved By |
|------|-----------|---------------|-------------|
| G2 has no runtime gate in code | n/a | a sink property cannot be proved by a local file; the reviewed flip commit + decision D013 is the honest gate (R3) | plan |
| No data migration for existing projects | n/a | merge-not-clobber already preserves consent; a migration would be unasked complexity (R4) | plan |
| `verify-live` may report BLOCKED for months | n/a | FR-008 demands the named blocker, not a pass; the blocked path is a first-class outcome | spec |