# Schema Contract: TelemetryPayload (`dk.run.v1`, telemetry projection)

> Formal contract for the privacy-scrubbed outbound representation of a run.
> The machine-readable contract is `schemas/dk.run.v1.json` (committed, drift-gated);
> this document pins the **projection rules** that turn a ledger `Run` into a payload.

## Purpose

The payload any run may export to an observability sink. It is the same `dk.run.v1`
document the ledger writes — scrubbed **in shape** so it still validates against
`schemas/dk.run.v1.json` — never a passthrough dict and never a new wire schema.
Consumers: carbon's `HarnessRun` ingest (via `events.py`) and the future OTLP span
source (via `spans.py`); humans via `dkify telemetry preview <run_id>`.

## Storage

- **Backend**: project-local filesystem
- **Location**: `.dk/telemetry/outbox/<run_id>.json` while pending;
  `.dk/telemetry/outbox/dead/<run_id>.json` after exhausted retries
- **Lifecycle**: written by the exporter at command end; validated before egress;
  deleted after a `sent.jsonl` append; the audit trail is the journal, not the outbox

## Projection (whitelist is total)

| Ledger field | Projected as | Rule |
|--------------|--------------|------|
| `run_id`, `command`, `kind`, `parent_run_id` | kept | identity |
| `agent`, `model_alias`, `model_id` | kept | attribution facts |
| `feature`, `task_id` | kept | identifiers |
| `started_at`, `ended_at` | kept | timing |
| `outcome`, `result_channel` | kept | verdict; **all four channels project** |
| `tokens`, `turns`, `cost_estimate_usd`, `cost_actual_usd`, `cost_is_stale` | kept | consumption |
| `commit_sha` | kept | hash, not content |
| `files_touched` | `[]` | paths never leave |
| `gates` | sub-object: `name`, `command`, `exit_code`, `elapsed_ms`; `stdout_tail`/`stderr_tail` = `""` | gate tails never leave |
| `worktree` | `null` | absolute path |
| `session_token` | `null` | credential-shaped |
| `error` | `null` | may embed paths/secrets |
| `result` | rebuilt: `{ok, outcome}` only | never passthrough; reviewer text never leaves |
| `schema` | `"dk.run.v1"` | discriminator |

Any field not listed is **dropped**. Adding a ledger field cannot leak it.

## Validation rules (`validate_payload`, hand-rolled)

The runtime never imports `jsonschema` (dev-only, per `pyproject.toml` trade; precedent
`src/dkify/packs/validate.py`). `validate_payload(payload) -> list[str]` returns
violations (empty = valid):

- `schema == "dk.run.v1"` and `run_id`/`command` present
- no key outside the projected surface (the schema's `additionalProperties: false` is
  satisfied by construction, but the checker re-asserts it — a broken projection must
  fail here, not at the sink)
- type checks on the projected surface: ints are ints, `files_touched` is `[]`,
  gate tails are `""`, nullable fields are `None` or their type
- `remote_hash` is **never** a payload field — it rides in the sidecar
  (`OutboxItem.meta.remote_hash`) and the span attributes

Tests prove `validate_payload == jsonschema.validate(payload, dk.run.v1.json)` on real
records — the hand-rolled checker is the runtime guard; the real schema is the CI guard
(SC-008).

## Invariants

- Total whitelist: the payload contains only the fields above (FR-005).
- All four `result_channel` values (`file | sentinel | artifacts | none`) project
  cleanly — no crash, no skip, no degradation (FR-006, SC-010).
- Deterministic: the same ledger record always produces the same payload (NFR-001).
- Nothing egresses without a passing `validate_payload` (FR-009).
- The payload never contains the raw git remote; only `remote_hash` (US-4).

## Tags

`[PRIVY]`, `[NOLOG]`, `[ZVAL]`, `[VERSN]`