# Data Model — phase7-telemetry

> Entities, fields, relationships, validation rules, and state transitions for the
> telemetry exporter (dkify#13), the `upgrade --adopt` on-ramp (dkify#26), and the
> goose result-channel ride-along (dkify#27).
> **Spec**: `spec.md` · **Plan**: `plan.md` · Machine-readable contracts:
> `contracts/` and the exported `schemas/dk.run.v1.json`.

## Entities

### Run (existing — input, not changed)

Already in `src/dkify/ledger/schema.py`; persisted at `.dk/runs/<run_id>/run.json`
by `src/dkify/ledger/store.py`. The input to every projection.

| Field | Type | Notes |
|-------|------|-------|
| `run_id` | str | PK, sortable, names no model |
| `command` | str | e.g. `dk.plan` |
| `kind` | `command\|phase\|task\|wave\|worker` | |
| `outcome` | Outcome literal | 13 values |
| `gates` | list[GateResult] | **source of `dk.gate` spans — never the transcript** |
| `result_channel` | `file\|sentinel\|artifacts\|none` | **must project cleanly for all four** (FR-006) |
| `started_at` / `ended_at` | datetime \| None | `duration_s` derived |
| `tokens` | TokenUsage | prompt/completion/thinking |
| `cost_estimate_usd` / `cost_actual_usd` / `cost_is_stale` | float/bool | kept — not sensitive |
| `files_touched` | list[str] | **scrubbed — paths never leave the machine** |
| `worktree`, `session_token`, `error`, `result` | varied | **scrubbed or whitelist-rebuilt** |

### TelemetryPayload (new — the outbound record)

The privacy-scrubbed `dk.run.v1` document. **Same schema as the ledger record** —
`schemas/dk.run.v1.json` — so "validated before it leaves the machine" (FR-009) reuses
the committed contract instead of inventing a second, divergent one.

- **Storage**: one file per run at `.dk/telemetry/outbox/<run_id>.json`
- **Lifecycle**: written at export; consumed by the detached flush; deleted after a
  `sent.jsonl` append; moved to `outbox/dead/` after 8 failed attempts.

**Projection rules (the whitelist — FR-005):**

| Ledger field | Projected as | Why |
|--------------|--------------|-----|
| `run_id`, `command`, `kind`, `parent_run_id` | kept | structural, not sensitive |
| `agent`, `model_alias`, `model_id` | kept | cost/leaderboard facts, not prompt content |
| `feature`, `task_id` | kept | identifiers, not content |
| `started_at`, `ended_at` | kept | timing |
| `outcome`, `result_channel` | kept | the run's verdict |
| `tokens`, `turns`, `cost_*` | kept | consumption totals |
| `files_touched` | `[]` | **paths never leave**; counts live in span attributes |
| `gates` | `name`, `command`, `exit_code`, `elapsed_ms` kept; `stdout_tail`, `stderr_tail` → `""` | **gate tails never leave** |
| `commit_sha` | kept | a hash, not content |
| `worktree` | `null` | **absolute path** |
| `session_token` | `null` | **credential-shaped** (`[NOLOG]`) |
| `error` | `null` | may embed paths/secrets/transcript |
| `result` | rebuilt from a whitelisted key list only (`ok`, `outcome`) | **never a passthrough dict** |
| `schema` | `dk.run.v1` | discriminator |

A projection is a **total whitelist**: any ledger field not listed above is dropped.
Adding a field to the ledger cannot leak it.

**Validation**: `validate_payload(payload)` — a hand-rolled checker (precedent:
`src/dkify/packs/validate.py`) enforcing required keys, `additionalProperties: false`
tolerance (i.e. the projection emits nothing the schema forbids), field presence and
types for the projected surface. `jsonschema` is **dev-only** (declared trade in
`pyproject.toml`); the runtime never imports it. Tests prove
`validate_payload == jsonschema(dk.run.v1.json)` on real records (dual validation).

### OutboxItem (new — delivery state)

The transport half of an export. **Never egresses; local state only.**

- **Storage**: `.dk/telemetry/outbox/<run_id>.json` (payload) + `<run_id>.meta.json`
  (sidecar)
- **Lifecycle**: `pending → delivering → delivered | dead` (see state machine)

| Field | Type | Notes |
|-------|------|-------|
| `run_id` | str | join key to the payload |
| `kind` | `otlp-send \| harness-events` | which sink path |
| `created_at` | ISO-8601 UTC | export time |
| `attempts` | int | 0..8 |
| `next_attempt_at` | ISO-8601 UTC \| null | backoff schedule owner |
| `remote_hash` | str | **sha256 of the git remote, computed once at export** — the flush and audit never need the raw URL |
| `endpoint` | str | sink URL |

**Backoff schedule (FR-009):** retries at `1m → 5m → 30m → 2h → 12h`,
**eight attempts total** (the schedule above plus the 12h retry = 1 initial + 7 retries
is wrong — the accepted reading is 1 initial + 7 retried deliveries where the last is at
12h; implementation pins the constant and the test asserts exactly 8 attempts with the
five named intervals), then the item moves to `outbox/dead/` with **one log line**.

### SentJournalEntry (new — the audit trail)

Append-only record of what actually left the machine. **`[IMMUT]` — never modified,
never rewritten** (contrast: the ledger *index* is rewritten per run; the journal is not).

- **Storage**: `.dk/telemetry/sent.jsonl` — one JSON object per line, `a`-append
- **Lifecycle**: append-only

| Field | Type | Notes |
|-------|------|-------|
| `ts` | ISO-8601 UTC | when the sink accepted it |
| `kind` | `otlp-send \| harness-events` | |
| `run_id` | str | |
| `payload_sha256` | str | of the exact payload sent — audit compares against this |
| `bytes` | int | payload size |
| `endpoint` | str | sink URL |
| `http_status` | int | 2xx |

`telemetry audit <run_id>` re-renders the payload deterministically from the projection
(using the stored `remote_hash`) and asserts it equals `payload_sha256` (FR-014,
NFR-001).

### ConsentConfig (new — configuration)

The three-key gate (FR-011) plus kill switch. Lives in `.dk/config.yaml`:

```yaml
telemetry:
  enabled: false        # all three of these must be truthy…
  org_id: null          # …and org_id must be a real org
  otlp:   {enabled: false, endpoint: https://otlp.datakinetic.com}
  events: {enabled: false, endpoint: https://api.datakinetic.com}
```

- **Effective-on** iff `DK_TELEMETRY != "0"` **and** `enabled` **and** `org_id` **and**
  the per-sink `enabled` for the sink in question.
- `DK_TELEMETRY=0` always wins — suppresses outbox writes, the detached flush, and the
  journal (FR-012).
- Credentials are **not** part of this entity: they live in `~/.dk/credentials.json`
  (existing store, second key namespace) — never under `.dk/` (FR-015).
- `enable` refuses when `org_id` is unset; renders the exact payload from a real local
  run; requires typed confirmation (FR-011).

### SpanRecord (new — derived, not stored)

One projected OTLP span. Derived **at flush time** by `spans_from_run(...)` — pure,
deterministic, network-free.

| Field | Type | Notes |
|-------|------|-------|
| `name` | str | `dk.run` (root) \| `dk.gate` (per GateResult) |
| `kind` | `ROOT \| SPAN` | |
| `trace_id` / `span_id` | str | derived from `run_id` — deterministic |
| `start_time` / `end_time` | ISO-8601 UTC | run window for root; elapsed for gates |
| `status` | `ok \| error` | root: outcome; gate: `exit_code == 0` |
| `attributes` | dict | **whitelisted** — see `contracts/otlp-spans.md` |

Rules (FR-007, SC-013):
- **`dk.gate` spans come from `Run.gates`, never from transcript events.** A run whose
  transcript is only `run_start` → `run_end` still yields one span per gate.
- The gate tail is never an attribute.
- `dk.repo.remote_hash` is the root span's repository identifier — the git remote appears
  only as a hash.

## Relationships

```
Run 1 ─── 0..* GateResult        (existing — source of dk.gate spans)
Run 1 ─── 1 TelemetryPayload     (projected at export; schema dk.run.v1)
Run 1 ─── 0..1 OutboxItem        (delivery state while pending)
Run 1 ─── 0..* SentJournalEntry  (one per delivered sink write)
Run 1 ─── 0..* SpanRecord        (derived at flush, never persisted)
1 ConsentConfig governs all exporters (project-level)
1 ~/.dk/credentials.json store feeds all sinks (machine-level)
```

## State transitions

```
OutboxItem:
  pending (written at export)
    └─ flush takes it → delivering
         ├─ 2xx        → delivered    → appends SentJournalEntry → deletes item
         └─ failure    → attempts += 1
              ├─ attempts < 8 → pending (next_attempt_at = schedule[attempts])
              └─ attempts = 8 → dead    → moved to outbox/dead/ + one log line

DK_TELEMETRY=0:
  export → no OutboxItem created at all (SC-009)

ConsentConfig:
  telemetry.enabled + org_id + sink.enabled all truthy ⇄ effective-on
  DK_TELEMETRY=0 → effective-off, regardless of keys
```

## Invariants

- **Whitelist**: no payload ever contains a hostname, username, absolute path,
  transcript, diff, file content, gate tail, reviewer text, or credential-shaped
  string; the git remote appears only as `remote_hash`. (FR-005, enforced by SC-004.)
- **Schema-before-egress**: nothing leaves the machine unless
  `validate_payload` passes (FR-009, SC-008).
- **All four result channels project**: `file | sentinel | artifacts | none` all
  produce a clean payload — `none`/`sentinel` never crash, skip, or degrade (FR-006,
  SC-010).
- **Journal is append-only**: a `sent.jsonl` line is never modified or deleted
  (`[IMMUT]`).
- **Out-of-process egress**: export only writes the outbox and spawns; a hung endpoint
  cannot delay a command beyond the spawn (NFR-002, SC-007).
- **Deterministic re-render**: same run → same payload and same spans; audit reproduces
  what `sent.jsonl` recorded (NFR-001, SC-011).
- **Consent is reversible**: local sent journal + audit mean enabling is auditable and
  fully reversible from the machine (NFR-003).

## Migration notes

- `.dk/telemetry/` is new; no migration of existing data. `.gitignore` gains
  `.dk/telemetry/` (outbox + sent.jsonl must never be committed — see FR-015's
  "credentials outside the project" sibling: the *artifacts* are also local-only).
- Config gains `telemetry:` via the `_ensure_telemetry_block` backfill in
  `upgrade.py` — same merge-not-clobber rule as `mesh:`/`plane:`/`distributor:`.
- Rollback: deleting the `telemetry:` block + `.dk/telemetry/` is complete and safe;
  `DK_TELEMETRY=0` is the instant switch.