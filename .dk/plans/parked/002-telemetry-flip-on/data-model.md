# Data Model — telemetry-flip-on

> Entities, fields, validation rules, and state transitions for dkify#42's flip-on
> work. **Spec**: `spec.md` · **Plan**: `plan.md` · **Research**: `research.md`.
> Phase-7 entities (`Run`, `TelemetryPayload`, outbox items, the `sent.jsonl`
> journal) are shipped and **unchanged** — this model covers the flip's new
> surface: how each external gate is represented, verified, and observed.

## Entities

### ExternalGate (process/coordination — not a runtime object)

The dependency/ownership record for one named external deliverable a flip-on step
waits on. **Source of truth:** `docs/telemetry-rollout-coordination.md`
(committed, per the spec header); each gate is additionally named inside the code
or task that sits on it (FR-011).

| Field | Type | Notes |
|-------|------|-------|
| `id` | str | e.g. `monorepo#69`, `dk-alchemy#1705`, `monorepo#65` |
| `owner_repo` | str | the repo that must deliver — `data-kinetic-carbon-monorepo`, `dk-alchemy` |
| `issue_url` | str | GitHub issue link |
| `gate_kind` | `route-live` \| `tenancy` \| `credentials` | the mechanism class (research R3) |
| `live_state` | `pending` \| `verified` | 404/403 probes, open issues, absent credentials → `pending`; a positive probe run, a recorded acceptance, or provisioned credentials → `verified` |
| `verify_date` | date \| null | last re-verification; stale after `mesh.stale_days` (7) → SC-006 |
| `blocks_step` | list[str] | dkify#42 item(s) this gate blocks (1 wire harness · 2 flip default · 3 live acceptance · 4 close-out) |

**State transitions**: `pending → verified` only via the gate's own mechanism
(R3) — a live 401 probe (G1), a recorded #1705 acceptance in `decisions.md` (G2),
or credentials present (G3). `verified → pending` on re-verification failure
(route regressed to 404; acceptance superseded; credentials revoked). There is no
transition that skips verification.

### ProbeRecord (new — `.dk/telemetry/probes.jsonl`)

Append-only record of each harness-route probe, written by the flush pass that
consumed it (FR-001: "the probe result is recorded with the run that consumed
it"; US-5: deferral reasons observable in *probe records*). Modeled on the
`sent.jsonl` journal pattern (`[IMMUT]` append-only, `[NOLOG]` never records the
probe token or any credential).

| Field | Type | Notes |
|-------|------|-------|
| `schema` | `"dk.probe.v1"` | fixed; the contract version (`[VERSN]`) |
| `ts` | ISO-8601 UTC | probe time |
| `endpoint` | str | the configured events API base (public constant, never a credential) |
| `org_id` | str \| null | tenant probed — only the consent-config value |
| `status` | int | HTTP status **or** `0` = `NETWORK_ERROR` (fail-closed) |
| `ready` | bool | `status not in (404, 0)` — exactly `probe_harness_runs`' answer |
| `scope` | str | the flush pass id / run id(s) this probe decided (e.g. `flush:2026-09-07T06-00-00Z-pass3`) |
| `delivered` / `deferred` | int | harness items delivered / deferred in that pass — the observable consequence |

**Validation** (hand-rolled checker, `probes.py`, mirroring `validate.py`):
`schema` is the fixed literal; `status` is an `int` in `0..599`; `ready ==
(status not in (404, 0))`; `ts` parses as UTC; `endpoint` matches the configured
base shape; no record may contain a bearer token, password, or `authorization`
field (`[NOLOG]` — tested with a credential-shaped fixture).

**Lifecycle**: written and appended by a single `record()` writer under
append-with-flush; read-only elsewhere (`recent()`, `status` readout). Deletion
is not supported (`[IMMUT]`); the file is gitignored (`/dk/telemetry/`).

### IngestTenancy (external — observed, not stored)

State of the OTLP edge's per-org partition / per-org-credential safety. **Not a
runtime object and never probed by dkify**: it is a property of the sink,
verified by external acceptance (dk-alchemy#1705) and recorded in
`decisions.md` + the coordination map (research R3). The code-facing artifact of
the flip is the shipped default (`TelemetryDefaults.otlp_default` → `true`)
arriving in the reviewed flip commit.

### CredentialsBundle (external — runtime-checked)

Real org credentials required for live acceptance (FR-008): a Clerk profile plus
an `otlp` basic-auth namespace in `~/.dk/credentials.json` (0600), or
`DK_API_TOKEN` in CI. Presence is checked **at acceptance time**, never assumed;
absence is reported as the named blocker monorepo#65 (machine-to-machine auth not
yet available) with a non-zero "blocked" outcome (FR-008).

### TelemetryDefaults (shipped configuration — flipped)

The canonical `default_telemetry_block()` values. **Pre-flip** (current):
`enabled: false`, `org_id: null`, `otlp.enabled: false`, `events.enabled: false`.
**Post-flip**: `otlp.enabled: true` only. `enabled`, `org_id`, and
`events.enabled` are unchanged — the three-key consent gate (FR-007) and the
`DK_TELEMETRY=0` kill switch are untouched. The flip is a code change, not a
runtime switch (R3/R4): an install that upgraded to a post-flip release simply
has the new default, and merge-not-clobber keeps every existing project's
explicit values (FR-006).

**State transition** (`dkify telemetry enable`): the command writes
`enabled: true`, `org_id`, and — post-flip — **both** sinks' `enabled: true`
(R4-2). Pre-flip it writes only `events.enabled: true` as today. Refuses while
`org_id` is unset, unchanged.

### CoordinationMap

`docs/telemetry-rollout-coordination.md` — the spec's named single source of
truth for all remaining flip-on work: gate → owner repo → issue → live state →
verify date. Referenced (never duplicated) by `data-model.md`, `plan.md`, and
`research.md`. Refresh rule: each gate re-verified within `mesh.stale_days` (7
days, SC-006); `dkify mesh check` flags stale rows.

## Relationships

```
ExternalGate (G1 route-live) ──runtime probe──▶ ProbeRecord (probes.jsonl)
ExternalGate (G2 tenancy)     ──recorded acceptance──▶ decisions.md D013 + CoordinationMap
ExternalGate (G3 credentials) ──runtime check──▶ CredentialsBundle (acceptance step)
TelemetryDefaults.otlp_default ──flip commit──▶ enable() consents otlp sink
ProbeRecord.ready=false ──deferral──▶ outbox item stays pending (observable via status/probes)
```

## State transition summary (the flip state machine)

| State | Meaning | Entered by | Exits to |
|-------|---------|------------|----------|
| Inert (pre-flip) | All three gates pending; harness deferred; OTLP default off | phase-7 ship | **Gated-flip** when G2 acceptance recorded, or **Harness-live** when G1 probed 401 |
| Harness-live | G1 verified; harness events deliver + journal (SC-001) | live 401 probe (3 consecutive, SC-001) | Inert if route regresses to 404 (FR-004) |
| Gated-flip | G2 verified; default flipped; `enable` consents both sinks | flip commit (M3) | live-acceptance when G3 satisfied |
| Live (shipped) | G1+G2+G3 all verified; SC-003 trace proven under exactly one tenant | verify-live PASS | any gate re-verification failure → the responsible step re-reports the named blocker |

No transition egresses telemetry while its gate is unproven (US-5 / SC-004):
harness delivery is probe-gated at flush time, OTLP default flip still requires
the consent keys, and live acceptance never reports a trace it did not find.